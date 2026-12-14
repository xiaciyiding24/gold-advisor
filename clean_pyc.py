#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""clean_pyc.py — 上传前一键清理包内所有二进制缓存（gold-advisor）。

平台禁止上传二进制文件：任何 .pyc/.pyo/__pycache__/.pytest_cache 都会
导致整包被拒。即使所有入口脚本都设置了 sys.dont_write_bytecode=True，
外部以 `python -c "import ..."` 方式导入仍会生成 pyc，且 __init__.py
自身无法保护自己（Python 先编译再执行）。

因此**上传前必须运行本脚本**（零依赖，只用标准库）：

    python clean_pyc.py            # 清理并报告
    python clean_pyc.py --check    # 只检查不删除（供 CI/守门用）

退出码：0 = 干净（或已清理完成），1 = --check 发现残留。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
BINARY_SUFFIXES = {".pyc", ".pyo"}
CACHE_DIRS = {"__pycache__", ".pytest_cache"}
# 平台拒收的其他二进制（本包不应出现，一并扫描以防万一）
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp", ".webp",
               ".pdf", ".docx", ".xlsx", ".pptx", ".zip", ".so", ".dll",
               ".exe", ".db", ".sqlite", ".sqlite3"}
DOC_ASSET = "assets/cover.png"  # README 功能配图：唯一豁免的文档资产


def scan(root: Path = SKILL_DIR) -> list:
    """返回包内所有违规二进制/缓存的相对路径。"""
    bad = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        rel_dir = Path(dirpath).relative_to(root)
        for d in dirnames:
            if d in CACHE_DIRS:
                bad.append((rel_dir / d).as_posix() + "/")
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(root).as_posix()
            if rel == DOC_ASSET:
                continue
            if p.suffix.lower() in BINARY_SUFFIXES or p.suffix.lower() in BINARY_EXTS:
                bad.append(rel)
    return sorted(bad)


def clean(root: Path = SKILL_DIR) -> int:
    """删除所有缓存目录与 pyc，返回删除项数。"""
    removed = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for d in list(dirnames):
            if d in CACHE_DIRS:
                shutil.rmtree(Path(dirpath) / d, ignore_errors=True)
                removed += 1
        for fn in filenames:
            p = Path(dirpath) / fn
            if p.suffix.lower() in BINARY_SUFFIXES:
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
    return removed


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    check_only = "--check" in argv
    found = scan()
    if check_only:
        if found:
            print("✗ 发现二进制/缓存文件（上传会被拒收）:")
            for rel in found[:50]:
                print("  " + rel)
            if len(found) > 50:
                print(f"  ... 另有 {len(found) - 50} 项")
            return 1
        print("✓ 干净：包内无二进制/缓存文件，可以上传")
        return 0
    n = clean()
    remaining = scan()
    print(f"已清理 {n} 项缓存；剩余违规项 {len(remaining)}")
    for rel in remaining[:20]:
        print("  " + rel)
    return 0 if not remaining else 1


if __name__ == "__main__":
    sys.exit(main())
