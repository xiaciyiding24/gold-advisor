#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""政策事件因子（factors_policy_event.py）

分量:
  联邦基金利率路径(50%): FRED DFF 近 3 个月变化，降息周期利多黄金
  政策事件定性(50%): ctx["policy_events"]=[{"event","impact"}]，
    由 SKILL.md 工作流的 LLM 研判提供（FOMC/关税/进口配额/财政等）。
缺 FRED 时只用事件；两者都缺 → data_ok False。

DFF 是**日频**序列：历史实现按"3 期"取变化，实际只覆盖 3 个交易日，
却把文案写成"3 个月"，且 ×200 的标定让单次 FOMC 会议（25bp）就打满
±50。现在按自然日窗口取变化（自动识别频率），标定也放宽。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_fred import fetch_fred_series
from gold_advisor.factors_base import (clamp, series_change_over_days,
                                       window_text)

FACTOR = "policy_event"
NAME = "政策事件"

#: 利率路径观察窗口（自然日）≈ 3 个月
RATE_WINDOW_DAYS = 91

#: 标定锚点：3 个月内 50bp 的政策利率变动 → 满分 ±50
#: （历史 ×200 会在 25bp 即饱和，退化成二值信号）
RATE_SCALE = 100.0


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    series = ctx.get("dff")
    if series is None:
        series = fetch_fred_series("DFF")

    s_path, dr = None, None
    win = ""
    if series:
        vals = [s.get("value") for s in series if s.get("value") is not None]
        if len(vals) >= 4:
            dr = series_change_over_days(series, RATE_WINDOW_DAYS)
            if dr is not None:
                s_path = clamp(-dr * RATE_SCALE, -50.0, 50.0)
                win = window_text(series, RATE_WINDOW_DAYS)

    events = ctx.get("policy_events") or []
    s_events = (clamp(sum(e.get("impact", 0) for e in events) / len(events))
                if events else None)

    parts = [(s, w) for s, w in ((s_path, 0.5), (s_events, 0.5))
             if s is not None]
    if not parts:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "联邦基金利率与政策事件均不可用", "detail": {}}
    w_sum = sum(w for _, w in parts)
    total = clamp(sum(s * w for s, w in parts) / w_sum)
    rate_txt = (f"政策利率近3个月{win or ''}"
                f"{'升' if dr > 0 else '降' if dr < 0 else '平'}"
                f"{abs(dr):.2f}pct" if dr is not None else "利率路径不可用")
    ev_txt = f"；事件研判{len(events)}条" if events else ""
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None,
            "confidence": 0.75 if len(parts) == 2 else 0.45,
            "data_ok": True,
            "detail": {"score_rate_path": round(s_path, 1)
                       if s_path is not None else None,
                       "score_events": round(s_events, 1)
                       if s_events is not None else None,
                       "rate_window": win,
                       "rate_chg_pct": round(dr, 3) if dr is not None else None,
                       "events": events},
            "note": f"{rate_txt}{ev_txt}，政策面对黄金"
                    f"{'偏多' if total > 10 else '偏空' if total < -10 else '中性'}"}
