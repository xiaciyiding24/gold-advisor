#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sample/ mock 数据加载（sample_loader.py）

离线测试与网络全挂时的最后降级层；mtime 记忆化避免重复读盘。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "sample"

_MEMO: dict = {}


def load_sample(name: str, default=None):
    """读 sample/<name>.json；不存在返回 default。"""
    global _MEMO
    p = SAMPLE_DIR / f"{name}.json"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return default
    hit = _MEMO.get(str(p))
    if hit and hit.get("mtime") == mtime:
        return hit["data"]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    _MEMO[str(p)] = {"mtime": mtime, "data": data}
    return data


def load_hist_sample(iid: str) -> list:
    """读标的 sample K线：sample/hist_<IID>.json → rows 列表。"""
    data = load_sample(f"hist_{iid.upper()}")
    if isinstance(data, dict):
        return list(data.get("rows") or [])
    if isinstance(data, list):
        return data
    return []


def reset_memo() -> None:
    """测试用：清空记忆化缓存。"""
    global _MEMO
    _MEMO = {}
