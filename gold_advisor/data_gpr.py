#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""地缘政治风险指数 GPR（gpr.py）—— Geopolitical Risk Index

Caldara & Iacoviello (2022, AER) 公开数据（月度，免费）:
  https://www.policyuncertainty.com/gpr_files/data_gpr_export.csv
GPR 总指数 + GPRT（恐怖主义）+ GPRC（国家间冲突）。
地缘紧张→避险需求→利多黄金，是地缘因子的可量化锚。
"""
from __future__ import annotations

from typing import List, Optional

from gold_advisor.errors import http_get_text
from gold_advisor.data_cache import cache_get, cache_set

GPR_URL = "https://www.policyuncertainty.com/gpr_files/data_gpr_export.csv"


def fetch_gpr(limit: Optional[int] = None,
              use_cache: bool = True) -> List[dict]:
    """GPR 月度序列 → [{month, gpr, gprt, gprc}] 升序；失败返回 []。

    TTL 7 天（月度数据）。
    """
    ck = "gpr_index"
    if use_cache:
        hit = cache_get(ck, ttl=7 * 86400)
        if hit is not None:
            return hit[-limit:] if limit else hit
    try:
        text = http_get_text(GPR_URL, referer="https://www.policyuncertainty.com/",
                             timeout=25, retries=2)
    except Exception:
        return []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return []
    header = [p.strip().strip('"').lower() for p in lines[0].split(",")]
    try:
        m_i = next(i for i, p in enumerate(header)
                   if p in ("month", "date") or "month" in p)
    except StopIteration:
        return []
    gpr_i = next((i for i, p in enumerate(header) if p == "gpr"), None)
    gprt_i = next((i for i, p in enumerate(header) if p == "gprt"), None)
    gprc_i = next((i for i, p in enumerate(header) if p == "gprc"), None)
    rows: List[dict] = []
    for ln in lines[1:]:
        parts = [p.strip().strip('"') for p in ln.split(",")]
        if len(parts) <= m_i or not parts[m_i]:
            continue
        try:
            row = {"month": parts[m_i][:7]}
            row["gpr"] = float(parts[gpr_i]) if gpr_i is not None else None
            row["gprt"] = float(parts[gprt_i]) if gprt_i is not None else None
            row["gprc"] = float(parts[gprc_i]) if gprc_i is not None else None
            rows.append(row)
        except (ValueError, IndexError):
            continue
    rows.sort(key=lambda x: x["month"])
    if rows and use_cache:
        cache_set(ck, rows)
    return rows[-limit:] if limit else rows
