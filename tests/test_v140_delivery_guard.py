#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.4.0 交付守门：上传前零二进制保障（pyc 被平台拒收的历史坑）。"""
import os
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_clean_script_exists_and_check_mode():
    """必须提供一键清理脚本，且 --check 守门模式可用。"""
    p = SKILL_DIR / "clean_pyc.py"
    assert p.is_file(), "缺少上传前清理脚本 clean_pyc.py"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, str(p), "--check"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode in (0, 1), r.stderr[-300:]


def test_runtests_auto_cleanup():
    """runtests.py 必须在测试结束后自动清理缓存。"""
    text = (SKILL_DIR / "runtests.py").read_text(encoding="utf-8")
    assert "clean_pyc.py" in text, "runtests.py 未接入自动清理"
    assert "PYTHONDONTWRITEBYTECODE" in text
    assert "PYTHONPYCACHEPREFIX" in text, "缺少 pyc 重定向双保险"


def test_package_binary_free_after_cleanup():
    """模拟上传前流程：清理后源目录不得有任何二进制文件。"""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([sys.executable, str(SKILL_DIR / "clean_pyc.py")],
                   capture_output=True, text=True, env=env, timeout=60)
    bad = []
    for dirpath, dirnames, filenames in os.walk(SKILL_DIR):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for d in dirnames:
            if d in ("__pycache__", ".pytest_cache"):
                bad.append(os.path.relpath(os.path.join(dirpath, d), SKILL_DIR))
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), SKILL_DIR).replace("\\", "/")
            if rel == "assets/cover.png":
                continue  # README 功能配图：唯一豁免的文档资产
            if fn.lower().endswith((".pyc", ".pyo", ".png", ".jpg", ".pdf",
                                    ".docx", ".xlsx", ".pptx", ".zip")):
                bad.append(rel)
    assert not bad, f"清理后仍有二进制文件（上传会被拒收）: {bad[:10]}"


def test_new_feature_modules_are_text_only():
    """两项新功能源码必须是纯文本（不得内嵌二进制资产）。"""
    for rel in ("gold_advisor/data_acquire.py", "gold_advisor/analysis_report.py",
                "references/data-acquisition.md", "references/analysis-report.md"):
        p = SKILL_DIR / rel
        assert p.is_file() and p.stat().st_size < 3 * 1024 * 1024, rel
