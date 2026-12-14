#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Monte Carlo bootstrap（models_monte_carlo.py）

移动块 bootstrap（块长5日）重采样历史日收益，累计到各周期，
输出分布分位数（P10/P50/P90 偏移量）。中心漂移由集成层另行叠加
（MC 只提供分布形状，避免循环依赖）。
"""
from __future__ import annotations

import random
from typing import List

from gold_advisor.models_horizons import HORIZON_TD

BLOCK = 5


def bootstrap_quantiles(rets: List[float], paths: int = 2000,
                        seed: int = 42) -> dict:
    """→ {h: {"q10": 分位对数收益, "q50": ..., "q90": ...}}（零漂移）"""
    out = {h: {} for h in HORIZON_TD}
    if len(rets) < 60:
        return out
    max_td = max(HORIZON_TD.values())
    log_rets = []
    for x in rets:
        lx = math_log(x)
        if lx is not None:
            log_rets.append(lx)
    n = len(log_rets)
    rng = random.Random(seed)
    cum = {h: [] for h in HORIZON_TD}
    for _ in range(max(paths, 100)):
        walk = []
        while len(walk) < max_td:
            # 上界含端点：+1 才能覆盖到最后一根收益
            # （历史实现用 n-BLOCK，最新一根收益永远采不到 → off-by-one）
            start = rng.randrange(0, max(1, n - BLOCK + 1))
            block = log_rets[start:start + BLOCK]
            if not block:
                continue
            walk.extend(block)
        for h, td in HORIZON_TD.items():
            cum[h].append(sum(walk[:td]))
    for h in HORIZON_TD:
        vals = cum[h]
        if not vals:
            continue
        # 去样本漂移：MC 只提供分布形状，中心漂移由集成均值唯一决定
        # （否则历史漂移与集成 mean_h 双重计入，区间被系统性推高）
        m = sum(vals) / len(vals)
        series = sorted(v - m for v in vals)
        k = len(series)

        def q(p):
            idx = min(k - 1, max(0, int(p * (k - 1))))
            return series[idx]

        out[h] = {"q10": round(q(0.10), 5), "q50": round(q(0.50), 5),
                  "q90": round(q(0.90), 5)}
    return out


def math_log(x: float):
    """简单收益 → 对数收益；仅 x<=-1（log 无定义）返回 None。
    注意：负收益必须保留，否则 bootstrap 只采样上涨日造成巨大正偏。"""
    import math
    if x > -1:
        return math.log(1.0 + x)
    return None
