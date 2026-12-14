#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""关联资产因子（factors_correlated.py）

  VIX 水平(35): >25 避险升温利多 / <15 risk-on 略利空
  美股 20日(25): risk-off（标普下跌）利多黄金
  金银比 20日(20): 急升=避险主导利多；急降=工业需求主导中性偏空
  原油 20日(20): 通胀信号利多
分量缺数据自动剔除重归一。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_prices import fetch_history
from gold_advisor.factors_base import clamp, closes_of, pct_change

FACTOR = "correlated_assets"
NAME = "关联资产"


def _mom(iid: str, days: int = 60, n: int = 20,
         ctx: Optional[dict] = None):
    ctx = ctx or {}
    rows = ctx.get(f"{iid.lower()}_rows")
    if rows is None:
        rows = fetch_history(iid, days=days).get("rows") or []
    closes = closes_of(rows)
    return pct_change(closes, n)


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    detail, parts = {}, []

    # VIX 水平
    vix_rows = ctx.get("vix_rows")
    if vix_rows is None:
        vix_rows = fetch_history("VIX", days=30).get("rows") or []
    if vix_rows:
        vix = closes_of(vix_rows)[-1]
        if vix > 0:
            if vix >= 25:
                s_vix = 28.0
            elif vix >= 20:
                s_vix = 12.0
            elif vix >= 15:
                s_vix = 0.0
            else:
                s_vix = -12.0
            detail["vix"] = round(vix, 2)
            detail["score_vix"] = s_vix
            parts.append((s_vix, 0.35))

    # 美股 risk-off
    spx_m = _mom("SPX", ctx=ctx)
    if spx_m is not None:
        s_spx = clamp(-spx_m * 300.0, -25.0, 25.0)
        detail["spx_mom_20d_pct"] = round(spx_m * 100, 2)
        detail["score_spx"] = round(s_spx, 1)
        parts.append((s_spx, 0.25))

    # 金银比
    # GC 序列的取用规则（历史 bug：把目标自身 K 线当 GC 用）：
    #   1) ctx 里已注入真 gc_rows → 直接用；
    #   2) 目标本身就是 GC → 可复用自身 klines；
    #   3) 其他标的（ETF/沪金/纸黄金…）→ 一律回落到联网取 GC，
    #      绝不能用目标自身涨幅冒充金价（会把 ETF 溢价扩张误读成避险）。
    gc_ctx = dict(ctx)
    if ctx.get("gc_rows") is None:
        gc_ctx.pop("gc_rows", None)
        if iid == "GC" and ctx.get("klines"):
            gc_ctx["gc_rows"] = ctx["klines"]
    au_m = _mom("GC", ctx=gc_ctx)
    ag_m = _mom("SILVER", ctx=ctx)
    if au_m is not None and ag_m is not None and ag_m != -1.0:
        ratio_chg = (1 + au_m) / (1 + ag_m) - 1.0
        s_ratio = clamp(ratio_chg * 200.0, -20.0, 20.0)
        detail["au_ag_ratio_chg_20d_pct"] = round(ratio_chg * 100, 2)
        detail["score_ratio"] = round(s_ratio, 1)
        parts.append((s_ratio, 0.20))

    # 原油（通胀信号）
    wti_m = _mom("WTI", ctx=ctx)
    if wti_m is not None:
        s_wti = clamp(wti_m * 80.0, -20.0, 20.0)
        detail["wti_mom_20d_pct"] = round(wti_m * 100, 2)
        detail["score_wti"] = round(s_wti, 1)
        parts.append((s_wti, 0.20))

    if not parts:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "关联资产数据均不可用", "detail": {}}
    w_sum = sum(w for _, w in parts)
    total = clamp(sum(s * w for s, w in parts) / w_sum)
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None,
            "confidence": 0.7 if len(parts) >= 3 else 0.4,
            "data_ok": True, "detail": detail,
            "note": f"关联资产共振度{total:+.0f}"
                    f"（VIX/美股/金银比/油，{len(parts)}项参与）"}
