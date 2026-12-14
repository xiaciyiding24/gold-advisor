#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SPDR 黄金ETF持仓（spdr.py）—— 资金流向因子数据源

SPDR Gold Shares 官方持仓 CSV（免费公开）:
  https://www.spdrgoldshares.com/assets/dynamic/GLD/GLD_US_archive_EN.csv
列含日期、收盘、黄金盎司/吨数。全球最大黄金ETF的持仓增减是
机构资金流向的经典代理指标。
"""
from __future__ import annotations

from typing import List, Optional

from gold_advisor.errors import http_get_text
from gold_advisor.data_cache import cache_get, cache_set

SPDR_URL = ("https://www.spdrgoldshares.com/assets/dynamic/GLD/"
            "GLD_US_archive_EN.csv")


def _norm_date(raw: str) -> str:
    """SPDR 官方 CSV 日期为 MM/DD/YYYY，归一化为 ISO（排序依赖）。"""
    raw = str(raw).strip().strip('"')
    parts = raw.split("/")
    if len(parts) == 3 and len(parts[2]) == 4:
        try:
            return (f"{parts[2]}-{int(parts[0]):02d}-{int(parts[1]):02d}")
        except ValueError:
            return raw
    return raw


def fetch_gld_holdings(limit: Optional[int] = None,
                       use_cache: bool = True) -> List[dict]:
    """GLD 持仓序列 → [{date, tonnes, nav}] 按日期升序；失败返回 []。

    TTL 12h。失败不抛异常（因子层做缺数据降级）。
    """
    ck = "spdr_gld_holdings"
    if use_cache:
        hit = cache_get(ck, ttl=12 * 3600)
        if hit is not None:
            return hit[-limit:] if limit else hit
    try:
        text = http_get_text(SPDR_URL,
                             referer="https://www.spdrgoldshares.com/",
                             timeout=25, retries=2)
    except Exception:
        return []
    rows: List[dict] = []
    # 用 csv.reader 解析（数据行含千分位引号逗号，简单 split 会错位）
    import csv as _csv
    import io as _io
    try:
        table = list(_csv.reader(_io.StringIO(text)))
    except Exception:
        return []
    table = [r for r in table if any(str(c).strip() for c in r)]
    if len(table) < 2:
        return []
    header = [str(c).strip().lower() for c in table[0]]
    try:
        date_i = next(i for i, p in enumerate(header) if "date" in p)
    except StopIteration:
        return []
    tonnes_i = next((i for i, p in enumerate(header)
                     if "tonnes" in p or "tones" in p), None)
    nav_i = next((i for i, p in enumerate(header)
                  if "nav" in p and "asset" not in p), None)
    if tonnes_i is None:
        return []
    for parts in table[1:]:
        if len(parts) <= max(date_i, tonnes_i):
            continue
        try:
            d = _norm_date(parts[date_i])
            tonnes = float(str(parts[tonnes_i]).replace(",", ""))
            row = {"date": d, "tonnes": tonnes, "nav": None}
            if nav_i is not None and nav_i < len(parts):
                try:
                    row["nav"] = float(str(parts[nav_i]).replace(",", ""))
                except ValueError:
                    pass
            rows.append(row)
        except (ValueError, IndexError):
            continue
    # CSV 倒序（最新在前）→ 升序
    rows.sort(key=lambda x: x["date"])
    if rows and use_cache:
        cache_set(ck, rows)
    return rows[-limit:] if limit else rows
