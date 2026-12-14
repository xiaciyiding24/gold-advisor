#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ARIMA 模型（models_arima_model.py）

statsmodels ARIMA（log 价格，小阶网格按 AIC 选阶）。
多步预测 → 各周期累计预期对数收益；失败返回 ok=False，
集成层自动降权，绝不让模型异常拖垮主流程。
"""
from __future__ import annotations

import math
import warnings
from typing import List, Optional

from gold_advisor.models_horizons import HORIZON_TD

MIN_SAMPLES = 80
_CANDIDATE_ORDERS = [(1, 1, 1), (0, 1, 1), (2, 1, 1)]


def forecast(closes: List[float], max_td: int = 252,
             orders: Optional[List[tuple]] = None) -> dict:
    """→ {"ok", "by_horizon": {h: {"ret": 累计预期对数收益}}, "order"}

    orders: 候选阶数网格；回测传单阶 [(1,1,1)] 提速（fast 模式）。
    """
    out = {"ok": False, "by_horizon": {}}
    if len(closes) < MIN_SAMPLES:
        return out
    try:
        import numpy as np
        from statsmodels.tsa.arima.model import ARIMA
    except ImportError:
        return out
    y = [math.log(c) for c in closes if c > 0]
    if len(y) < MIN_SAMPLES:
        return out
    use_orders = list(orders) if orders else list(_CANDIDATE_ORDERS)
    best = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            for order in use_orders:
                try:
                    fit = ARIMA(np.array(y[-500:]), order=order,
                                trend="n").fit()
                    aic = float(getattr(fit, "aic", float("inf")))
                    if not math.isfinite(aic):
                        continue
                    if best is None or aic < best[0]:
                        best = (aic, fit, order)
                except Exception:
                    continue
        except Exception:
            return out
    if best is None:
        return out
    _, fit, order = best
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fc = fit.get_forecast(steps=max_td)
            mean = fc.predicted_mean  # 未来各步的 log 价格水平
    except Exception:
        return out
    last = y[-1]
    for h, td in HORIZON_TD.items():
        try:
            cum = float(mean[td - 1]) - last  # 累计对数收益
        except (IndexError, TypeError):
            continue
        out["by_horizon"][h] = {"ret": round(max(-0.5, min(0.5, cum)), 5)}
    out["ok"] = bool(out["by_horizon"])
    out["order"] = list(order)
    out["aic"] = round(best[0], 1)
    return out
