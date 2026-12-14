#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实际利率因子（factors_real_rate.py）

实际利率是黄金定价之锚（黄金无息，实际利率=持金机会成本）。
10年期 TIPS 收益率（FRED: DFII10，月频）：
  水平分量(60%): 越高越利空
  趋势分量(40%): 近3个月上行→利空、下行（降息/通胀预期升）→利多

标定锚点：3 个月 50bp 的实际利率变动 → 趋势分量满分 ±40
（历史 ×400 会在 10bp 即饱和，退化成二值信号）。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_fred import fetch_fred_series
from gold_advisor.factors_base import clamp, series_change

FACTOR = "real_rate"
NAME = "实际利率"

#: 趋势分量标定：50bp 变动 → ±40
TREND_SCALE = 80.0


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    series = ctx.get("dfii10")
    if series is None:
        series = fetch_fred_series("DFII10")
    if not series:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "FRED 实际利率数据不可用", "detail": {}}
    latest = series[-1]["value"]
    s_level = clamp(-(latest - 1.0) * 40.0, -80.0, 80.0)
    dr3m = series_change(series, 3)   # 月频序列：3 期 = 3 个月
    dr10 = series_change(series, 10)
    # 取幅度更大的窗口，但**文案必须跟着实际窗口走**
    # （历史实现无论取到哪个窗口都写"3月变动"，可能把 10 个月说成 3 个月）
    dr, win_months = None, None
    if dr10 is not None and (dr3m is None or abs(dr10) > abs(dr3m)):
        dr, win_months = dr10, 10
    elif dr3m is not None:
        dr, win_months = dr3m, 3
    if dr is None:
        s_trend = 0.0
    else:
        s_trend = clamp(-dr * TREND_SCALE, -40.0, 40.0)
    total = clamp(s_level * 0.6 + s_trend * 0.4)
    if total > 10:
        direction = "利多"
    elif total < -10:
        direction = "利空"
    else:
        direction = "中性"
    win_txt = f"{win_months}月" if win_months else "—"
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None, "confidence": 0.9, "data_ok": True,
            "detail": {"as_of": series[-1].get("date", ""),
                       "tips_10y_pct": round(latest, 3),
                       "chg_pct": round(dr, 3) if dr is not None else None,
                       "chg_window_months": win_months,
                       "chg_3m_pct": round(dr, 3)
                       if (dr is not None and win_months == 3) else None,
                       "score_level": round(s_level, 1),
                       "score_trend": round(s_trend, 1)},
            "note": (f"10Y TIPS 实际利率 {latest:.2f}%（{win_txt}变动"
                     f"{dr:+.2f}pct），"
                     f"持金机会成本{'上升' if dr and dr > 0 else '下降' if dr and dr < 0 else '平稳'}，"
                     f"对黄金{direction}")}
