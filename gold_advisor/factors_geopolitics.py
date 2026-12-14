#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""地缘局势因子（factors_geopolitics.py）

量化锚: GPR 地缘政治风险指数（Caldara & Iacoviello, 月度）。
  相对分量(70%): 最新值 / 12个月均值
  水平分量(30%): 绝对水平（>150 历史高位加成）
定性接口: ctx["events"] = [{"event": ..., "impact": -100~100}, ...]
（由 SKILL.md 工作流的 LLM 新闻研判提供），有事件时以 30% 权重并入。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_gpr import fetch_gpr
from gold_advisor.factors_base import clamp

FACTOR = "geopolitics"
NAME = "地缘局势"


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    rows = ctx.get("gpr")
    if rows is None:
        rows = fetch_gpr(limit=24)
    events = ctx.get("events") or []

    s_quant, gpr_now, data_ok = 0.0, None, False
    if rows:
        vals = [r.get("gpr") for r in rows if r.get("gpr") is not None]
        if len(vals) >= 6:
            gpr_now = vals[-1]
            mean12 = sum(vals[-12:]) / min(len(vals), 12)
            ratio = gpr_now / mean12 if mean12 else 1.0
            s_rel = clamp((ratio - 1.0) * 80.0, -30.0, 80.0)
            s_lvl = clamp((gpr_now - 100.0) / 50.0 * 20.0, -20.0, 30.0)
            s_quant = clamp(s_rel * 0.7 + s_lvl * 0.3)
            data_ok = True

    s_events = None
    if events:
        s_events = clamp(sum(e.get("impact", 0) for e in events)
                         / len(events))

    if data_ok and s_events is not None:
        total = clamp(s_quant * 0.7 + s_events * 0.3)
        conf = 0.85
    elif data_ok:
        total = s_quant
        conf = 0.7
    elif s_events is not None:
        total = s_events
        conf = 0.4
    else:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "GPR 指数与事件定性均不可用", "detail": {}}

    ev_txt = f"；事件研判{len(events)}条（均分{s_events:.0f}）" if events else ""
    if gpr_now is not None:
        note = (f"GPR 指数 {gpr_now:.0f}，地缘紧张度"
                f"{'高于' if s_quant > 10 else '低于' if s_quant < -10 else '持平于'}"
                f"近一年常态{ev_txt}")
    else:
        note = f"GPR 数据不可用，仅事件定性{ev_txt}"
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None, "confidence": conf, "data_ok": True,
            "detail": {"gpr_latest": gpr_now,
                       "gpr_series_months": len(rows) if rows else 0,
                       "score_quant": round(s_quant, 1),
                       "score_events": round(s_events, 1)
                       if s_events is not None else None,
                       "events": events},
            "note": note}
