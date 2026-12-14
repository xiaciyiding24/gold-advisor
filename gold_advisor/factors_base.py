#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""因子通用工具（factors_base.py）：打分映射 + 序列统计。"""
from __future__ import annotations

import math
from datetime import date
from typing import List, Optional, Sequence


def clamp(x: float, lo: float = -100.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def lin_map(x: float, in_lo: float, in_hi: float,
            out_lo: float = -100.0, out_hi: float = 100.0) -> float:
    """线性映射并截断（in_lo→out_lo, in_hi→out_hi；区间可反向）。"""
    if in_hi == in_lo:
        return (out_lo + out_hi) / 2.0
    ratio = (x - in_lo) / (in_hi - in_lo)
    return clamp(out_lo + ratio * (out_hi - out_lo))


def pct_change(closes: Sequence[float], n: int) -> Optional[float]:
    """n 期涨跌幅（最新 vs n 期前）；样本不足返回 None。"""
    if len(closes) <= n or n <= 0:
        return None
    base = closes[-1 - n]
    if not base or base <= 0:
        return None
    return closes[-1] / base - 1.0


def sma(closes: Sequence[float], n: int) -> Optional[float]:
    if len(closes) < n or n <= 0:
        return None
    return sum(closes[-n:]) / n


def rsi(closes: Sequence[float], n: int = 14) -> Optional[float]:
    """Wilder RSI；样本不足返回 None。"""
    if len(closes) < n + 1:
        return None
    gains, losses = 0.0, 0.0
    for i in range(-n, 0):
        chg = closes[i] - closes[i - 1]
        if chg >= 0:
            gains += chg
        else:
            losses -= chg
    avg_gain = gains / n
    avg_loss = losses / n
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def stdev_annualized(daily_rets: Sequence[float]) -> Optional[float]:
    """日收益年化波动率（√252）；样本不足返回 None。"""
    if len(daily_rets) < 10:
        return None
    mean = sum(daily_rets) / len(daily_rets)
    var = sum((r - mean) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
    return math.sqrt(var) * math.sqrt(252.0)


def closes_of(rows: List[dict]) -> List[float]:
    return [float(r.get("close") or 0.0) for r in rows
            if r.get("close")]


def series_change(series: List[dict], periods: int = 3) -> Optional[float]:
    """序列最近 periods 期变化量（value 键），不足返回 None。"""
    vals = [s.get("value") for s in series if s.get("value") is not None]
    if len(vals) <= periods:
        return None
    return vals[-1] - vals[-1 - periods]


def infer_step_days(series: List[dict], max_points: int = 24) -> Optional[float]:
    """推断序列的观测间隔（天）。取最近若干点日期间隔的中位数。

    FRED 各序列频率不同：DFII10 是月频、DFF 是日频。
    不区分频率就按"3 期"取变化，会把日频的 3 个交易日说成"3 个月"。
    """
    dates = [str(s.get("date", ""))[:10] for s in series if s.get("date")]
    if len(dates) < 3:
        return None
    pts = dates[-min(len(dates), max_points):]
    deltas: List[int] = []
    for a, b in zip(pts, pts[1:]):
        try:
            d = date.fromisoformat(b) - date.fromisoformat(a)
        except (ValueError, TypeError):
            continue
        deltas.append(d.days)
    if not deltas:
        return None
    deltas.sort()
    return float(deltas[len(deltas) // 2])


def periods_for_days(series: List[dict], days: int) -> int:
    """把"自然日窗口"换算成观测期数（频率未知时按月频估）。"""
    step = infer_step_days(series)
    if not step or step <= 0:
        return max(1, int(round(days / 30.0)))
    return max(1, int(round(days / step)))


def series_change_over_days(series: List[dict], days: int) -> Optional[float]:
    """按自然日窗口取序列变化量（自动适配日频/月频）。"""
    return series_change(series, periods_for_days(series, days))


def window_text(series: List[dict], days: int) -> str:
    """窗口的人类可读描述（文案必须与实际窗口一致）。"""
    n = periods_for_days(series, days)
    step = infer_step_days(series)
    if step is not None and step <= 3:
        return f"{n}个交易日(约{days}天)"
    if step is not None and step >= 25:
        return f"{n}个月"
    return f"{n}期"
