#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""美元因子（factors_usd_dollar.py）

黄金以美元计价，美元指数与金价长期负相关。
评分 = 动量分量(50%) + 均值偏离分量(50%)，方向取反（美元强→利空金）。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_prices import fetch_history
from gold_advisor.factors_base import clamp, closes_of, pct_change, sma

FACTOR = "usd_dollar"
NAME = "美元"


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    rows = ctx.get("dxy_rows")
    if rows is None:
        rows = fetch_history("DXY", days=90).get("rows") or []
    closes = closes_of(rows)
    if len(closes) < 25:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "DXY 数据不可用", "detail": {}}

    mom20 = pct_change(closes, 20) or 0.0
    # 标定: DXY 20日±5% 即满量程 ±60（美元波动幅度远小于个股）
    s_mom = clamp(-mom20 * 1200.0, -60.0, 60.0)
    ma60 = sma(closes, 60)
    if ma60:
        dev = closes[-1] / ma60 - 1.0
        s_ma = clamp(-dev * 500.0, -40.0, 40.0)
        ma_note = f"DXY {'高于' if dev > 0 else '低于'}60日均线{abs(dev) * 100:.1f}%"
    else:
        s_ma, ma_note = 0.0, "均线样本不足"
    total = clamp(s_mom * 0.5 + s_ma * 0.5)
    d = rows[-1]["date"]
    note = (f"DXY 20日{'涨' if mom20 >= 0 else '跌'}{abs(mom20) * 100:.1f}%，"
            f"{ma_note}，对黄金{'承压' if total < -10 else '利多' if total > 10 else '中性'}")
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None, "confidence": 0.85 if len(closes) >= 60 else 0.6,
            "data_ok": True,
            "detail": {"as_of": d, "dxy": round(closes[-1], 3),
                       "mom_20d_pct": round(mom20 * 100, 2),
                       "score_mom": round(s_mom, 1),
                       "score_ma": round(s_ma, 1)},
            "note": note}
