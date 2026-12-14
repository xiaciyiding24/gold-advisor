#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FRED 宏观数据（fred.py）—— 实际利率与通胀（免费无 Key）

通道: https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SERIES_ID>
常用序列:
  DFII10   10年期 TIPS 实际收益率（黄金定价核心因子）
  CPIAUCSL 美国CPI（长史实际金价调整）
  DFF      联邦基金利率
  DTWEXBGS 名义广义美元指数（DXY 备用）
"""
from __future__ import annotations

from typing import List, Optional

from gold_advisor.errors import http_get_text
from gold_advisor.data_cache import cache_get, cache_set

FRED_BASE = "https://fred.stlouisfed.org/graph/fredgraph.csv"

#: 常用序列中文名（报告/摘要展示用）
SERIES_NAMES = {
    "DFII10": "10年期TIPS实际收益率",
    "CPIAUCSL": "美国CPI指数",
    "DFF": "联邦基金利率",
    "DTWEXBGS": "美元名义广义指数",
}


def fetch_fred_series(series_id: str = "DFII10", limit: Optional[int] = None,
                      use_cache: bool = True) -> List[dict]:
    """拉取 FRED 序列 → [{date, value}]（按日期升序）；失败返回 []。

    TTL 12h（宏观日频数据无需频繁刷新）。
    """
    series_id = str(series_id).strip().upper()
    ck = f"fred_{series_id}"
    if use_cache:
        hit = cache_get(ck, ttl=12 * 3600)
        if hit is not None:
            rows = hit
            return rows[-limit:] if limit else rows
    url = f"{FRED_BASE}?id={series_id}"
    try:
        text = http_get_text(url, referer="https://fred.stlouisfed.org/",
                             timeout=20, retries=2)
    except Exception:
        return []
    rows: List[dict] = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return []
    header = lines[0].split(",")
    try:
        date_i = header.index("observation_date")
        val_i = header.index(series_id)
    except ValueError:
        # 兼容旧表头 DATE / <series>
        date_i, val_i = 0, 1
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) <= max(date_i, val_i):
            continue
        raw = parts[val_i].strip()
        if raw in ("", ".", "NA"):
            continue  # FRED 缺失值
        try:
            rows.append({"date": parts[date_i].strip()[:10],
                         "value": float(raw)})
        except ValueError:
            continue
    rows.sort(key=lambda x: x["date"])
    if rows and use_cache:
        cache_set(ck, rows)
    return rows[-limit:] if limit else rows


def latest_value(rows: List[dict]) -> Optional[dict]:
    """取序列最新非空值。"""
    return rows[-1] if rows else None
