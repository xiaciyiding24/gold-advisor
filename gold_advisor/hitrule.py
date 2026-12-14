#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一的方向命中判定（hitrule.py）

历史上"命中率"存在三套互不自洽的口径，用户看到的数字因此自相矛盾：
  1) 存证口径（kb_forecast_store.resolve_forecast）：
     up→realized>0、down→realized<0、neutral→|realized|≤**固定 1%**
  2) 回测口径（models_backtest.backtest_model）：
     连续收益的符号一致率，且 `pred == 0` 用浮点精确等于，
     命中条件是 `abs(realized) < 0.5%`——退化模型白拿命中
  3) 校准口径（kb_followup.calibration）：只统计 realized>0 的频率

本模块给出**唯一口径**，存证、回测、校准三处共用：

  up      → realized > 0            命中
  down    → realized < 0            命中
  neutral → |realized| ≤ 中性带      命中
  无方向（预测恰好 0）→ **不计入样本**（既不算命中也不算失手）

中性带按周期缩放：黄金 1 周的常态波动远小于 1 年，固定 ±1% 的中性带
会让 1y 的中性预测几乎必然判负，系统性拉低长周期命中率。
"""
from __future__ import annotations

from typing import Optional

#: 各周期中性带（%），按该周期的常态波动量级标定
NEUTRAL_BAND_PCT = {
    "1w": 0.5,
    "1m": 1.0,
    "3m": 2.0,
    "6m": 3.0,
    "1y": 5.0,
}

DEFAULT_BAND_PCT = 1.0


def neutral_band_pct(horizon: Optional[str] = None,
                     override: Optional[float] = None) -> float:
    """中性带宽度（%）。override 优先（用于兼容旧调用）。"""
    if override is not None:
        try:
            return abs(float(override))
        except (TypeError, ValueError):
            pass
    return NEUTRAL_BAND_PCT.get(str(horizon or "").strip().lower(),
                                DEFAULT_BAND_PCT)


def judge_hit(direction: Optional[str], realized_ret_pct: float,
              predicted_ret_pct: Optional[float] = None,
              horizon: Optional[str] = None,
              band_pct: Optional[float] = None) -> Optional[int]:
    """方向命中判定。

    Returns:
        1  命中
        0  失手
        None 不计入样本（没有任何方向判断，如退化模型预测恰好 0）
    """
    try:
        r = float(realized_ret_pct or 0.0)
    except (TypeError, ValueError):
        return None
    d = str(direction or "").strip().lower()
    if d == "up":
        return 1 if r > 0 else 0
    if d == "down":
        return 1 if r < 0 else 0
    if d == "neutral":
        band = neutral_band_pct(horizon, band_pct)
        return 1 if abs(r) <= band else 0
    # 无显式方向：用预测收益符号判定（回测口径）
    if predicted_ret_pct is None:
        return None
    try:
        p = float(predicted_ret_pct or 0.0)
    except (TypeError, ValueError):
        return None
    if p > 0:
        return 1 if r > 0 else 0
    if p < 0:
        return 1 if r < 0 else 0
    # 预测恰好 0：没有方向判断，不计入样本（旧口径会给白送命中）
    return None
