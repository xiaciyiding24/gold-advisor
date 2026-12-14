#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""磁盘缓存（cache.py）

TTL 内重复拉取直接命中缓存；放在系统临时目录或 GOLD_ADVISOR_CACHE_DIR。
环境变量每次调用时读取，保证测试 monkeypatch.setenv 生效。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

from gold_advisor import config


def _cache_dir() -> Path:
    return config.resolve_cache_dir()


def _ttl_default() -> float:
    try:
        return float(os.environ.get("GOLD_ADVISOR_CACHE_TTL",
                                    str(config.load_config()
                                        .get("data_source", {})
                                        .get("cache_ttl", 600))))
    except (TypeError, ValueError):
        return 600.0


def cache_get(key: str, ttl: Optional[float] = None):
    """读磁盘缓存（未命中/过期/禁用返回 None）。

    ttl 语义: >0 正常 TTL 校验；==0 禁用（返回 None）；
    <0 不做时效校验（读任意陈旧数据，供网络全挂时兜底）。
    """
    use_ttl = _ttl_default() if ttl is None else float(ttl)
    if use_ttl == 0:
        return None
    p = _cache_dir() / f"{key}.json"
    try:
        if not p.exists():
            return None
        if use_ttl > 0:
            age = time.time() - p.stat().st_mtime
            if age > use_ttl:
                return None
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cache_set(key: str, data) -> bool:
    """写磁盘缓存（失败静默返回 False，不影响主流程）。"""
    if _ttl_default() <= 0:
        return False
    try:
        d = _cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{key}.json").write_text(
            json.dumps(data, ensure_ascii=False, default=str),
            encoding="utf-8")
        return True
    except (OSError, TypeError, ValueError):
        return False


def cache_clear(key_prefix: str = "") -> int:
    """清缓存（key_prefix 为空清全部），返回清除条数。"""
    d = _cache_dir()
    n = 0
    if not d.exists():
        return 0
    for p in d.glob(f"{key_prefix}*.json"):
        try:
            p.unlink()
            n += 1
        except OSError:
            continue
    return n
