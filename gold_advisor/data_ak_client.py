#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""akshare 客户端（ak_client.py）

上金所 Au9999 历史与 ETF 历史（东财源备用）。
风险预案：akshare 对 pandas 3.x 兼容性存疑——这里全部做候选列名映射 +
异常返回空列表，绝不让 akshare 的兼容性问题拖垮主流程。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import List, Optional

from gold_advisor.errors import safe_float


def _col(row: dict, *candidates):
    """候选键取值（akshare 多版本列名不一），全不中返回 None。"""
    for c in candidates:
        if c in row and row[c] not in (None, "", "-"):
            return row[c]
    return None


def _import_ak():
    import akshare  # noqa: F401
    return akshare


def fetch_sge_history(days: int = 250) -> List[dict]:
    """上金所 Au99.99 现货历史（ak.spot_hist_sge 全量，前端截取）。

    失败/未装返回 []。接口偏慢，调用方应配合长 TTL 缓存。
    """
    try:
        ak = _import_ak()
        df = ak.spot_hist_sge()
    except Exception:
        return []
    if df is None or df.empty:
        return []
    try:
        records = df.to_dict("records")
        rows = []
        for r in records:
            d = _col(r, "date", "日期")
            close = safe_float(_col(r, "close", "收盘", "收盘价"))
            if d is None or close <= 0:
                continue
            rows.append({
                "date": str(d)[:10],
                "open": safe_float(_col(r, "open", "开盘", "开盘价")),
                "high": safe_float(_col(r, "high", "最高", "最高价")),
                "low": safe_float(_col(r, "low", "最低", "最低价")),
                "close": close,
                "vol": safe_float(_col(r, "volume", "成交量"), 0.0),
            })
        rows.sort(key=lambda x: x["date"])
        return rows[-int(days):] if days else rows
    except Exception:
        return []


def fetch_etf_history_em(code: str, days: int = 250) -> List[dict]:
    """场内 ETF 日K（ak.fund_etf_hist_em，东财源备用通道）。失败返回 []。"""
    try:
        ak = _import_ak()
        start = (date.today() - timedelta(days=max(30, int(days) * 2))
                 ).strftime("%Y%m%d")
        df = ak.fund_etf_hist_em(symbol=str(code), period="daily",
                                 start_date=start, end_date="20500101",
                                 adjust="")
    except Exception:
        return []
    if df is None or df.empty:
        return []
    try:
        rows = []
        for r in df.to_dict("records"):
            d = _col(r, "日期", "date")
            close = safe_float(_col(r, "收盘", "close"))
            if d is None or close <= 0:
                continue
            rows.append({
                "date": str(d)[:10],
                "open": safe_float(_col(r, "开盘", "open")),
                "high": safe_float(_col(r, "最高", "high")),
                "low": safe_float(_col(r, "最低", "low")),
                "close": close,
                "vol": safe_float(_col(r, "成交量", "volume")),
            })
        rows.sort(key=lambda x: x["date"])
        return rows[-int(days):] if days else rows
    except Exception:
        return []
