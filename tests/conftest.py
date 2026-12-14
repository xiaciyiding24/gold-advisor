#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试全局夹具：sys.path 注入 + 环境隔离（离线 + 临时目录）。"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    """每个测试：临时缓存/状态/输出目录 + 强制离线。"""
    monkeypatch.setenv("GOLD_ADVISOR_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GOLD_ADVISOR_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("GOLD_ADVISOR_DB_PATH", str(tmp_path / "db" / "g.db"))
    monkeypatch.setenv("GOLD_ADVISOR_OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("GOLD_ADVISOR_OFFLINE", "1")
    monkeypatch.setenv("GOLD_ADVISOR_CACHE_TTL", "600")
    yield
