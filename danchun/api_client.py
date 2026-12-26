"""HTTP helpers for OpenAI-compatible relay endpoints.

No third-party HTTP library is needed: urllib follows the system proxy/TLS
configuration and keeps the packaged app small.
"""
from __future__ import annotations

import json
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable

from .model_catalog import dedupe_models

USER_AGENT = "DanchunTech/1.0"
_ENDPOINT_SUFFIXES = ("/chat/completions", "/completions", "/responses", "/models")


@dataclass
class FetchModelsResult:
    ok: bool
    models: list[str] = field(default_factory=list)
    base_url: str = ""
    latency_ms: int = 0
    status_code: int | None = None
    error: str = ""


@dataclass
class ConnectionTestResult:
    ok: bool
    message: str = ""
    latency_ms: int = 0
    status_code: int | None = None
    output: str = ""
    base_url: str = ""


@dataclass
class ModelCheck:
    model: str
    ok: bool
    latency_ms: int = 0
    message: str = ""
    output: str = ""


@dataclass
class VerifyModelsResult:
    ok: bool
    checks: list[ModelCheck] = field(default_factory=list)
    usable: list[str] = field(default_factory=list)
    excluded: list[ModelCheck] = field(default_factory=list)
    total: int = 0
    error: str = ""


def normalize_base_url(raw: str) -> str:
    """Validate an API base URL and strip a pasted endpoint path if present."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("请填写 Base URL。")
    if any(ch.isspace() for ch in value):
        raise ValueError("Base URL 中不能包含空格。")
    try:
        parts = urllib.parse.urlsplit(value)
        _ = parts.port  # raises ValueError for an invalid port
    except ValueError:
        raise ValueError("Base URL 格式不正确。") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("Base URL 应以 http:// 或 https:// 开头。")
    if not parts.hostname:
        raise ValueError("Base URL 缺少主机名。")
    path = (parts.path or "").rstrip("/")
    lowered = path.lower()
    for suffix in _ENDPOINT_SUFFIXES:
        if lowered.endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")
            break
    if not path:
        path = "/v1"
    return urllib.parse.urlunsplit((parts.scheme.lower(), parts.netloc, path, "", ""))


def candidate_bases(normalized: str) -> list[str]:
    """Common variants to try when a provider's base path is ambiguous."""
    bases = [normalized]
    path = urllib.parse.urlsplit(normalized).path.rstrip("/").lower()
    if not path.endswith("/v1"):
        bases.append(normalized + "/v1")
    return list(dict.fromkeys(bases))


def _decode_body(body: bytes | None) -> str:
    if not body:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return body.decode(enc)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", "replace")


def _collapse(text: str, limit: int = 500) -> str:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


def _message_from_object(obj: object) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        err = obj.get("error")
        if isinstance(err, str):
            return err
        if isinstance(err, dict):
            for key in ("message", "detail", "type", "code"):
                val = err.get(key)
                if isinstance(val, str) and val.strip():
                    return val
            return _message_from_object(err)
        for key in ("message", "detail", "msg", "error_description"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val
    return ""


def _body_message(body_text: str) -> str:
    text = (body_text or "").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        message = _message_from_object(parsed)
        if message.strip():
            return _collapse(message)
    except ValueError:
        pass
    plain = re.sub(r"<[^>]+>", " ", text)
    return _collapse(plain)


def _http_request(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict | None = None,
    timeout: float = 25.0,
) -> tuple[int | None, dict[str, str], bytes, str]:
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(6_000_000), ""
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(800_000)
        except Exception:
            body = b""
        return exc.code, {}, body, ""
    except urllib.error.URLError as exc:
        return None, {}, b"", _transport_error(exc.reason)
    except (TimeoutError, socket.timeout):
        return None, {}, b"", "请求超时，请检查网络或中转站是否可访问。"
    except ssl.SSLError as exc:
        return None, {}, b"", f"TLS 证书错误：{_collapse(str(exc), 180)}"
    except OSError as exc:
        return None, {}, b"", f"网络请求失败：{_collapse(str(exc), 180)}"
    except Exception as exc:  # keep network errors out of the UI thread
        return None, {}, b"", f"请求失败：{_collapse(str(exc), 180)}"


def _transport_error(reason: object) -> str:
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return "请求超时，请检查网络或中转站是否可访问。"
    if isinstance(reason, ssl.SSLError):
        return f"TLS 证书错误：{_collapse(str(reason), 180)}"
    if isinstance(reason, ConnectionRefusedError):
        return "连接被拒绝，请检查 Base URL 是否正确。"
    text = str(reason)
    lowered = text.lower()
    if "timed out" in lowered or "timeout" in lowered:
        return "请求超时，请检查网络或中转站是否可访问。"
    if "certificate" in lowered or "ssl" in lowered:
        return f"TLS 证书错误：{_collapse(text, 180)}"
    if "getaddrinfo" in lowered or "name or service not known" in lowered:
        return "无法解析域名，请检查 Base URL 或网络连接。"
    return f"网络请求失败：{_collapse(text, 180)}"


def _auth_headers(api_key: str, accept: str = "application/json") -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key.strip()}",
        "Accept": accept,
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
    }


def _iter_model_lists(payload: object):
    if isinstance(payload, list):
        yield payload
    elif isinstance(payload, dict):
        for key in ("data", "models", "result", "list", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                yield value
            elif isinstance(value, dict):
                for subkey in ("data", "models", "list", "items"):
                    if isinstance(value.get(subkey), list):
                        yield value[subkey]


def extract_model_ids(payload: object) -> list[str]:
    ids: list[str] = []
    for items in _iter_model_lists(payload):
        for item in items:
            if isinstance(item, str):
                candidate = item
            elif isinstance(item, dict):
                candidate = next(
                    (item.get(k) for k in ("id", "model", "slug", "name", "model_id") if isinstance(item.get(k), str) and item.get(k).strip()),
                    "",
                )
            else:
                candidate = ""
            if candidate.strip():
                ids.append(candidate)
    return dedupe_models(ids)


def fetch_models(base_url: str, api_key: str, timeout: float = 20.0) -> FetchModelsResult:
    started = time.perf_counter()
    try:
        normalized = normalize_base_url(base_url)
    except ValueError as exc:
        return FetchModelsResult(False, error=str(exc))
    key = (api_key or "").strip()
    if not key:
        return FetchModelsResult(False, error="请先填写 API Key。")
    candidates = candidate_bases(normalized)
    errors: list[str] = []
    for index, base in enumerate(candidates):
        status, headers, body, transport = _http_request("GET", base + "/models", _auth_headers(key), timeout=timeout)
        elapsed = int((time.perf_counter() - started) * 1000)
        if status is None:
            errors.append(transport)
            break  # a second path variant will not repair a transport failure
        text = _decode_body(body)
        if status == 200:
            try:
                payload = json.loads(text)
            except ValueError:
                errors.append("接口返回了 HTTP 200，但内容不是有效的 JSON 模型列表。")
                if index + 1 < len(candidates):
                    continue
                break
            ids = extract_model_ids(payload)
            if ids:
                return FetchModelsResult(True, models=ids, base_url=base, latency_ms=elapsed, status_code=200)
            errors.append("接口返回 HTTP 200，但模型列表为空。")
            if index + 1 < len(candidates):
                continue
            break
        detail = _body_message(text)
        suffix = f"：{detail}" if detail else ""
        errors.append(f"HTTP {status}{suffix}")
        if status in (401, 403):
            break
        if index + 1 >= len(candidates):
            break
    error = errors[-1] if errors else "获取模型失败，请检查 Base URL 与 API Key。"
    return FetchModelsResult(False, error=error, latency_ms=int((time.perf_counter() - started) * 1000))


def _output_text_from_json(obj: dict) -> str:
    direct = obj.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    chunks: list[str] = []
    output = obj.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        chunks.append(part["text"])
            elif isinstance(item.get("text"), str):
                chunks.append(item["text"])
    choices = obj.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            chunks.append(message["content"])
    return "".join(chunks).strip()


def _parse_stream(text: str) -> tuple[bool, str, str]:
    """Return (ok, message, output) for a Responses API SSE stream."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    chunks: list[str] = []
    errors: list[str] = []
    completed = False
    saw_event = False
    for block in re.split(r"\n\s*\n", normalized):
        data_lines = [line[5:].lstrip() for line in block.split("\n") if line.startswith("data:")]
        if not data_lines:
            continue
        payload = "\n".join(data_lines).strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        saw_event = True
        event_type = str(obj.get("type") or "")
        if event_type in ("error", "response.failed") or obj.get("error"):
            message = _message_from_object(obj.get("response")) if event_type == "response.failed" else ""
            message = message or _message_from_object(obj) or "模型调用失败"
            errors.append(message)
        if event_type == "response.output_text.delta" and isinstance(obj.get("delta"), str):
            chunks.append(obj["delta"])
        elif event_type == "response.output_text.done" and isinstance(obj.get("text"), str) and not chunks:
            chunks.append(obj["text"])
        elif event_type == "response.completed":
            completed = True
            response = obj.get("response")
            if isinstance(response, dict):
                if response.get("status") == "failed" or response.get("error"):
                    errors.append(_message_from_object(response) or "模型调用失败")
                if not chunks:
                    text_out = _output_text_from_json(response)
                    if text_out:
                        chunks.append(text_out)
        elif event_type == "response.incomplete":
            completed = True
    output = "".join(chunks).strip()
    if errors:
        return False, _collapse("; ".join(dict.fromkeys(errors)), 350), output
    if completed or output:
        return True, "", output
    if saw_event:
        return False, "流式响应中断，未收到完成事件。", output
    return False, "接口返回 HTTP 200，但没有可识别的响应内容。", output


def test_connection(base_url: str, api_key: str, model: str, timeout: float = 45.0, try_alternates: bool = True) -> ConnectionTestResult:
    """Make a real, minimal Responses API call to verify the default model."""
    started = time.perf_counter()
    try:
        normalized = normalize_base_url(base_url)
    except ValueError as exc:
        return ConnectionTestResult(False, message=str(exc))
    key = (api_key or "").strip()
    model_id = (model or "").strip()
    if not key:
        return ConnectionTestResult(False, message="请先填写 API Key。")
    if not model_id:
        return ConnectionTestResult(False, message="请先填写或选择默认模型。")
    payload = {
        "model": model_id,
        # Keep paid verification requests as small as possible. 8 output tokens
        # is enough to complete a tiny reply and caps accidental long answers.
        "input": "OK",
        "max_output_tokens": 8,
        "stream": True,
    }
    headers = _auth_headers(key, accept="text/event-stream, application/json")
    last_error = "连接测试失败。"
    candidates = candidate_bases(normalized) if try_alternates else [normalized]
    for index, base in enumerate(candidates):
        url = base + "/responses"
        status, response_headers, body, transport = _http_request("POST", url, headers, payload, timeout=timeout)
        elapsed = int((time.perf_counter() - started) * 1000)
        if status is None:
            return ConnectionTestResult(False, message=transport, latency_ms=elapsed, base_url=base)
        text = _decode_body(body)
        if status == 200:
            content_type = response_headers.get("content-type", "").lower()
            stripped = text.lstrip()
            if "text/event-stream" in content_type or stripped.startswith("data:") or stripped.startswith("event:"):
                ok, message, output = _parse_stream(text)
                if ok:
                    return ConnectionTestResult(True, message="连接测试通过", latency_ms=elapsed, status_code=200, output=output, base_url=base)
                last_error = message
            else:
                try:
                    obj = json.loads(text)
                except ValueError:
                    last_error = "接口返回 HTTP 200，但响应不是有效的 JSON 或 SSE。"
                else:
                    if isinstance(obj, dict) and obj.get("error"):
                        last_error = _collapse(_message_from_object(obj) or "模型调用失败", 350)
                    elif isinstance(obj, dict):
                        output = _output_text_from_json(obj)
                        return ConnectionTestResult(True, message="连接测试通过", latency_ms=elapsed, status_code=200, output=output, base_url=base)
                    else:
                        last_error = "接口返回了无法识别的响应格式。"
            if "未收到完成事件" in last_error or "没有可识别" in last_error:
                # The endpoint answered successfully but the stream format is unusable for Codex.
                continue
        else:
            detail = _body_message(text)
            last_error = f"HTTP {status}" + (f"：{detail}" if detail else "")
        if index + 1 >= len(candidates):
            break
        if status == 200:
            continue
        if status in (401, 403):
            break
    return ConnectionTestResult(False, message=last_error, latency_ms=int((time.perf_counter() - started) * 1000), base_url=normalized)


def _should_retry_check(result: ConnectionTestResult) -> bool:
    message = (result.message or "").lower()
    # Only a rate-limit rejection (which is answered before any generation)
    # is retried. Timeouts and 5xx responses might already have consumed tokens
    # server-side, so they are reported as failed instead of being retried.
    return "http 429" in message


def verify_models(
    base_url: str,
    api_key: str,
    models: list[str],
    *,
    timeout: float = 45.0,
    max_workers: int = 4,
    progress: Callable[[int, int, str, bool, str], None] | None = None,
) -> VerifyModelsResult:
    """Send a real minimal Responses request for every model before deployment."""
    ids = dedupe_models(models)
    if not ids:
        return VerifyModelsResult(False, error="没有可测试的模型。")
    if not (api_key or "").strip():
        return VerifyModelsResult(False, error="请先填写 API Key。")
    try:
        normalized = normalize_base_url(base_url)
    except ValueError as exc:
        return VerifyModelsResult(False, error=str(exc))
    total = len(ids)
    checks: list[ModelCheck | None] = [None] * total

    def check_one(index: int) -> ModelCheck:
        model_id = ids[index]
        result = test_connection(normalized, api_key, model_id, timeout=timeout, try_alternates=False)
        if not result.ok and _should_retry_check(result):
            time.sleep(1.2)
            result = test_connection(normalized, api_key, model_id, timeout=timeout, try_alternates=False)
        return ModelCheck(
            model=model_id,
            ok=result.ok,
            latency_ms=result.latency_ms,
            message=result.message if not result.ok else "",
            output=result.output,
        )

    workers = max(1, min(int(max_workers), total))
    done = 0
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="danchun-verify") as pool:
        future_map = {pool.submit(check_one, i): i for i in range(total)}
        for future in as_completed(future_map):
            index = future_map[future]
            try:
                check = future.result()
            except Exception as exc:  # a broken worker must become a failed check
                check = ModelCheck(model=ids[index], ok=False, message=f"测试异常：{exc}")
            checks[index] = check
            done += 1
            if progress is not None:
                try:
                    progress(done, total, check.model, check.ok, check.message)
                except Exception:
                    pass
    ordered = [check for check in checks if check is not None]
    usable = [check.model for check in ordered if check.ok]
    excluded = [check for check in ordered if not check.ok]
    return VerifyModelsResult(True, checks=ordered, usable=usable, excluded=excluded, total=total)
