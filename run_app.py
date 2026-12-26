"""PyInstaller / source entry point for 单纯科技."""
import sys

from danchun.main import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
