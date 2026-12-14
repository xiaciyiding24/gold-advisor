#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yfinance 客户端（yf_client.py）

国际标的（伦敦金 XAU、GLD、GDX、DXY、CNY=X 等）。
yfinance 未安装或网络失败时抛异常，由 prices.py 降级链接管。
"""
from __future__ import annotations

from typing import List

from gold_advisor.errors import safe_float


def _days_to_period(days: int) -> str:
    d = int(days)
    if d <= 7:
        return "5d"
    if d <= 30:
        return "1mo"
    if d <= 90:
        return "3mo"
    if d <= 180:
        return "6mo"
    if d <= 400:
        return "1y"
    if d <= 800:
        return "2y"
    if d <= 1300:
        return "5y"
    if d <= 2600:
        return "10y"
    if d <= 5500:
        return "15y"
    return "max"


def _with_timeout(fn, args=(), kwargs=None, timeout: float = 45.0):
    """线程级硬超时：yfinance 在部分网络下会长时间挂起，必须兜底。

    超时/异常返回 None（调用方按"无数据"降级，绝不拖垮主流程）。
    """
    import os
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as TE
    try:
        timeout = float(os.environ.get("GOLD_ADVISOR_YF_TIMEOUT",
                                       str(timeout)))
    except ValueError:
        pass
    with ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(fn, *args, **(kwargs or {}))
        try:
            return fut.result(timeout=timeout)
        except (TE, Exception):  # noqa: BLE001
            return None


def fetch_yf_history(symbol: str, days: int = 250) -> List[dict]:
    """日K历史 → [{date, open, high, low, close, vol}]；空数据/失败返回 []。"""
    return _with_timeout(_fetch_yf_history_impl, (symbol, days)) or []


def _fetch_yf_history_impl(symbol: str, days: int = 250) -> List[dict]:
    try:
        import yfinance as yf
    except ImportError:
        return []
    try:
        df = yf.Ticker(symbol).history(period=_days_to_period(days),
                                       interval="1d", auto_adjust=False)
    except Exception:
        return []
    if df is None or df.empty:
        return []
    rows: List[dict] = []
    try:
        for idx, r in df.iterrows():
            date = getattr(idx, "strftime", None)
            d = idx.strftime("%Y-%m-%d") if date else str(idx)[:10]
            rows.append({
                "date": d,
                "open": safe_float(r.get("Open")),
                "high": safe_float(r.get("High")),
                "low": safe_float(r.get("Low")),
                "close": safe_float(r.get("Close")),
                "vol": safe_float(r.get("Volume")),
            })
    except Exception:
        return []
    return [r for r in rows if r["close"] > 0]


def fetch_yf_quote(symbol: str) -> dict:
    """实时/最近收盘行情；失败返回 {}（45s 硬超时兜底）。"""
    return _with_timeout(_fetch_yf_quote_impl, (symbol,)) or {}


def _fetch_yf_quote_impl(symbol: str) -> dict:
    try:
        import yfinance as yf
    except ImportError:
        return {}
    try:
        df = yf.Ticker(symbol).history(period="5d", interval="1d",
                                       auto_adjust=False)
    except Exception:
        return {}
    if df is None or df.empty:
        return {}
    try:
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else last
        close = safe_float(last.get("Close"))
        prev_close = safe_float(prev.get("Close")) or close
        idx = df.index[-1]
        d = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        if close <= 0:
            return {}
        chg = (close / prev_close - 1.0) if prev_close else 0.0
        return {
            "name": symbol, "code": symbol,
            "price": close, "prev_close": prev_close,
            "open": safe_float(last.get("Open")),
            "high": safe_float(last.get("High")),
            "low": safe_float(last.get("Low")),
            "vol": safe_float(last.get("Volume")),
            "chg_pct": round(chg, 6),
        }
    except Exception:
        return {}
