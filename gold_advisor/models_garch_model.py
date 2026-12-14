#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""波动率模型（models_garch_model.py）

首选 GARCH(1,1)（arch 包）预测各周期波动率；
拟合失败自动降级 EWMA（λ=0.94, RiskMetrics 口径），
保证任何数据形态下都能给出波动率估计。
"""
from __future__ import annotations

import math
import warnings
from typing import List

from gold_advisor.models_horizons import HORIZON_TD

LAMBDA = 0.94


def returns(closes: List[float]) -> List[float]:
    return [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))
            if closes[i - 1] > 0 and closes[i] > 0]


def ewma_vol(rets: List[float]) -> float:
    """EWMA 日波动率。"""
    if not rets:
        return 0.01
    var = rets[0] ** 2
    for r in rets[1:]:
        var = LAMBDA * var + (1 - LAMBDA) * r * r
    return max(math.sqrt(var), 1e-4)


def garch_vol_forecast(rets: List[float], max_td: int = 252) -> dict:
    """→ {"ok", "method": "garch"|"ewma", "daily_vol",
          "by_horizon": {h: {"vol": 周期波动率(小数)}}}"""
    out = {"ok": False, "by_horizon": {}, "method": "ewma"}
    if len(rets) < 40:
        return out
    daily = None
    if len(rets) >= 100:
        try:
            import numpy as np
            from arch import arch_model
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                am = arch_model(np.array(rets[-500:]) * 100, vol="GARCH",
                                p=1, q=1, mean="Constant")
                res = am.fit(disp="off", show_warning=False)
                f = res.forecast(horizon=max_td, reindex=False)
                var = np.asarray(f.variance).flatten() / 10000.0
                daily = float(math.sqrt(var[0]))
                cum = {}
                for h, td in HORIZON_TD.items():
                    cum[h] = math.sqrt(float(np.sum(var[:td])))
                out["by_horizon"] = {h: {"vol": round(v, 5)}
                                     for h, v in cum.items()}
                out["method"] = "garch"
                out["alpha"] = round(float(res.params.get("alpha[1]", 0)), 3)
                out["beta"] = round(float(res.params.get("beta[1]", 0)), 3)
        except Exception:
            daily = None
    if daily is None:
        daily = ewma_vol(rets[-250:])
        for h, td in HORIZON_TD.items():
            out["by_horizon"][h] = {"vol": round(daily * math.sqrt(td), 5)}
    out["daily_vol"] = round(daily, 6)
    out["ok"] = True
    return out
