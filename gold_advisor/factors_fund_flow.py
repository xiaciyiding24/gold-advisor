#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""资金流向因子（factors_fund_flow.py）

分量:
  SPDR GLD 持仓 20 日变化(60%): 全球最大黄金ETF，机构资金代理
  沪金-COMEX 20日相对强弱(40%): 境内溢价=中国实物/投机需求强
缺 SPDR 时自动只留相对强弱（权重重归一）。
"""
from __future__ import annotations

from typing import Optional

from gold_advisor.data_prices import fetch_history
from gold_advisor.data_spdr import fetch_gld_holdings
from gold_advisor.factors_base import clamp, pct_change

FACTOR = "fund_flow"
NAME = "资金流向"


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    detail, notes = {}, []

    # ── SPDR 持仓 ──
    s_spdr, spdr_chg = None, None
    holdings = ctx.get("spdr")
    if holdings is None:
        holdings = fetch_gld_holdings(limit=40)
    if holdings:
        tonnes = [h.get("tonnes") for h in holdings
                  if h.get("tonnes") is not None]
        if len(tonnes) >= 21:
            base = tonnes[-21]
            if base:
                spdr_chg = tonnes[-1] / base - 1.0
                s_spdr = clamp(spdr_chg * 3000.0, -60.0, 60.0)
                detail["spdr_tonnes"] = round(tonnes[-1], 1)
                detail["spdr_chg_20d_pct"] = round(spdr_chg * 100, 2)
                notes.append(
                    f"SPDR持仓20日{'增' if spdr_chg >= 0 else '减'}"
                    f"{abs(spdr_chg) * 100:.1f}%")

    # ── 沪金-COMEX 相对强弱 ──
    s_spread, spread = None, None
    au = ctx.get("au_rows")
    if au is None:
        au = fetch_history("SHFE_AU", days=60).get("rows") or []
    gc = ctx.get("gc_rows")
    if gc is None:
        gc = fetch_history("GC", days=60).get("rows") or []
    au_c, gc_c = [r["close"] for r in au if r.get("close")], \
                 [r["close"] for r in gc if r.get("close")]
    if len(au_c) >= 21 and len(gc_c) >= 21:
        au_ret = pct_change(au_c, 20)
        gc_ret = pct_change(gc_c, 20)
        if au_ret is not None and gc_ret is not None:
            spread = au_ret - gc_ret
            s_spread = clamp(spread * 800.0, -40.0, 40.0)
            detail["au_gc_spread_20d_pct"] = round(spread * 100, 2)
            notes.append(f"沪金相对COMEX 20日{'强' if spread >= 0 else '弱'}"
                         f"{abs(spread) * 100:.1f}%")

    parts = [(s, w) for s, w in ((s_spdr, 0.6), (s_spread, 0.4))
             if s is not None]
    if not parts:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "SPDR 持仓与境内外价差数据均不可用", "detail": {}}
    w_sum = sum(w for _, w in parts)
    total = clamp(sum(s * w for s, w in parts) / w_sum)
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None,
            "confidence": 0.8 if len(parts) == 2 else 0.5,
            "data_ok": True,
            "detail": {**detail,
                       "score_spdr": round(s_spdr, 1) if s_spdr is not None else None,
                       "score_spread": round(s_spread, 1) if s_spread is not None else None},
            "note": "，".join(notes) or "资金流数据部分可用"}
