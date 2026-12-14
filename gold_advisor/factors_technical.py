#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技术面因子（factors_technical.py）

对标的自身K线打分（iid 默认 GC）:
  均线趋势(40): 收盘 vs SMA20/SMA60
  动量(30): 20日涨跌幅
  RSI(14) 位置(15): 超买略减分/超卖略加分（均值回归修正）
  250日高点邻近度(15): 距高点3%内=突破动能
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_prices import fetch_history
from gold_advisor.factors_base import clamp, closes_of, pct_change, rsi, sma

FACTOR = "technical"
NAME = "技术面"


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    rows = ctx.get("klines")
    if rows is None:
        rows = fetch_history(iid, days=280).get("rows") or []
    closes = closes_of(rows)
    if len(closes) < 30:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": f"{iid} K线数据不足", "detail": {}}

    s_ma = 0.0
    ma20, ma60 = sma(closes, 20), sma(closes, 60)
    above20 = ma20 and closes[-1] > ma20
    above60 = ma60 and closes[-1] > ma60
    if above20 and above60:
        s_ma = 40.0
    elif above20 or above60:
        s_ma = 12.0
    else:
        s_ma = -35.0

    mom20 = pct_change(closes, 20) or 0.0
    s_mom = clamp(mom20 * 1000.0, -30.0, 30.0)

    r = rsi(closes, 14)
    s_rsi = 0.0
    if r is not None:
        if r >= 70:
            s_rsi = -10.0
        elif r <= 30:
            s_rsi = 12.0

    s_high = 0.0
    # 高点窗口随实际样本自适应：K线不足 250 根时，"250日高点"其实是
    # N 日高点，文案与打分必须同步说明实际窗口，不能默认按 250 日讲。
    hi_win = min(250, len(closes))
    if len(closes) >= 60:
        hi = max(closes[-hi_win:])
        near = closes[-1] / hi - 1.0 if hi else -1.0
        if near > -0.03:
            s_high = 15.0

    total = clamp(s_ma + s_mom + s_rsi + s_high)
    trend_txt = ("多头排列" if above20 and above60 else
                 "空头排列" if not above20 and not above60 else "均线纠缠")
    hi_txt = (f"，距{hi_win}日高点{abs(near) * 100:.1f}%"
              if len(closes) >= 60 else "")
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None,
            "confidence": 0.8 if len(closes) >= 60 else 0.55,
            "data_ok": True,
            "detail": {"as_of": rows[-1]["date"],
                       "close": round(closes[-1], 2),
                       "ma20": round(ma20, 2) if ma20 else None,
                       "ma60": round(ma60, 2) if ma60 else None,
                       "rsi14": round(r, 1) if r is not None else None,
                       "mom_20d_pct": round(mom20 * 100, 2),
                       "high_window_days": hi_win,
                       "near_high_pct": round(near * 100, 2)
                       if len(closes) >= 60 else None,
                       "score_ma": s_ma, "score_mom": round(s_mom, 1),
                       "score_rsi": s_rsi, "score_high": s_high},
            "note": f"{trend_txt}，20日动量{mom20 * 100:+.1f}%"
                    f"{('，RSI ' + format(r, '.0f')) if r is not None else ''}"
                    f"{hi_txt}"}
