#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技术趋势外推模型（models_technical_model.py）

动量半衰期外推: 20日动量按「周期/20日 × 0.5 衰减」外推，
叠加 60 日趋势方向确认；不做长期线性外推（技术上不诚实）。
"""
from __future__ import annotations

import math
from typing import List

from gold_advisor.models_horizons import HORIZON_TD
from gold_advisor.factors_base import pct_change, sma


def forecast(closes: List[float]) -> dict:
    """→ {"ok", "by_horizon": {h: {"ret": 预期收益(小数), "vol": ...}}}"""
    out = {"ok": False, "by_horizon": {}}
    if len(closes) < 65:
        return out
    mom20 = pct_change(closes, 20)
    if mom20 is None:
        return out
    ma60 = sma(closes, 60)
    # 60日线上方=趋势确认全额动量；下方=动量衰减(不翻转方向)
    trend_confirm = 1.0
    if ma60:
        trend_confirm = 1.0 if closes[-1] > ma60 else 0.4
    # 20日动量年化外推（半衰）
    for h, td in HORIZON_TD.items():
        decay = min(td / 20.0, 6.0) * 0.5
        ret = mom20 * trend_confirm * decay
        ret = max(-0.18, min(0.18, ret))  # 单周期封顶 ±18%
        out["by_horizon"][h] = {"ret": round(ret, 5)}
    out["ok"] = True
    out["detail"] = {"mom_20d": round(mom20, 5),
                     "trend_confirm": trend_confirm}
    return out


def daily_vol(closes: List[float]) -> float:
    """日收益率标准差（样本不足返回 0.01 兜底）。"""
    rets = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))
            if closes[i - 1] > 0]
    if len(rets) < 20:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return max(math.sqrt(var), 1e-4)
