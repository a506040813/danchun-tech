# 单纯科技

一个极光玻璃风格的 **Codex 配置工具**：填写自己的 Base URL 和 API Key，一键检查运行环境、读取中转站 `/models` 模型列表，并写入 Codex 的 `config.toml` 与模型目录。

- 仅做 Codex 配置
- 不做逐模型测试，不调用模型推理
- API Key 在界面中始终只显示前 3 位和后 3 位，只有点击眼睛按钮才显示完整 Key
- 支持 Windows（x64）与 macOS

## 下载 macOS 版

macOS 版通过 GitHub Actions 自动构建：

1. 打开本仓库的 **Actions** 页面
2. 选择最新一次 **Build macOS app** 运行
3. 在页面底部 **Artifacts** 下载：
   - `danchun-tech-macos-arm64`：Apple Silicon（M1 / M2 / M3 / M4）
   - `danchun-tech-macos-x64`：Intel Mac
4. 解压下载的 zip，得到 `单纯科技.app`，拖到「应用程序」文件夹即可

> 当前 macOS 构建未签名、未公证，第一次打开需要在 Finder 中右键 `单纯科技.app` →「打开」，或到「系统设置 → 隐私与安全性」中允许打开。

macOS 上「一键安装并配置」会：

- 下载对应芯片版本的 Node.js（如缺少）
- 通过 npm 安装 Codex CLI（如缺少）
- 检查 Git；如果缺少 Git，会提示先在终端运行 `xcode-select --install`
- 读取 `/models` 列表并写入 `~/.codex/config.toml` 和 `~/.codex/danchun-model-catalog.json`

## 本地构建 macOS 版

需要 macOS 13 或更高版本、Python 3.12：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-build.txt
ROOT="$PWD"
ASSETS="$ROOT/danchun/assets"
python -m PyInstaller --noconfirm --clean --windowed \
  --name "单纯科技" \
  --icon "$ASSETS/icon.icns" \
  --add-data "$ASSETS:danchun/assets" \
  --osx-bundle-identifier "tech.danchun.codexconfig" \
  --distpath "$ROOT/dist" --workpath "$ROOT/build/work" --specpath "$ROOT/build" \
  "$ROOT/run_app.py"
ditto -c -k --keepParent "dist/单纯科技.app" "dist/单纯科技-macOS.zip"
```

Windows 构建使用 `danchun/assets/icon.ico` 与 `--add-data "danchun/assets;danchun/assets"`。

## 测试

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## 目录

- `danchun/`：程序源码
- `danchun/assets/`：图标与极光背景图
- `tests/`：自动化测试
- `tools/`：图标生成工具
- `.github/workflows/build-macos.yml`：macOS 双架构构建
- `使用说明.txt`：Windows 版说明（不进分发压缩包）

请勿把本机 `~/.codex`、`%APPDATA%\DanchunTech`、API Key 或 `.venv` 上传到仓库。
