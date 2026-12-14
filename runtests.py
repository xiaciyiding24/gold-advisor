#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一测试入口（runtests.py）

必须经本入口跑测试：
  1. 设置 PYTHONDONTWRITEBYTECODE=1，防 conftest 改写缓存 pyc 污染包目录；
  2. 测试结束后自动调用 clean_pyc.py 清理任何漏网缓存（包括子进程
     `python -c "import ..."` 生成的 pyc），保证测试完包仍是干净的；
  3. --online 追加联网冒烟标记。

历史坑：只靠 dont_write_bytecode 不够——外部 import 与 __init__.py 自身
仍会写 pyc，上传时整包被拒。测试后 cleanup 是最后一道防线。
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
# 双保险：即使子进程忽略 dont_write_bytecode，也把 pyc 重定向到系统临时目录
os.environ.setdefault("PYTHONPYCACHEPREFIX",
                      os.path.join(tempfile.gettempdir(), "gold-advisor-pycache"))

args = [sys.executable, "-m", "pytest", "tests", "-q"] + sys.argv[1:]
code = subprocess.call(args, cwd=str(ROOT))

# 测试结束后无条件清理，保证包内零二进制（联机/失败时同样清理）
cleanup = subprocess.call(
    [sys.executable, str(ROOT / "clean_pyc.py")],
    cwd=str(ROOT), env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
if cleanup != 0:
    print("⚠ 清理后仍有二进制残留，请手动运行 python clean_pyc.py",
          file=sys.stderr)

raise SystemExit(code)
