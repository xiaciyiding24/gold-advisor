#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""因子引擎汇总（factors_engine.py）

score_all: 八类因子 → 置信度加权总分 → 看多/中性/看空。
权重来自 config factors.weights（可 override），缺数据因子按
confidence=0 自然零权重，其余因子权重自动重归一。
"""
from __future__ import annotations

from typing import Dict, List, Optional

from gold_advisor import config
from gold_advisor import factors_central_bank as central_bank
from gold_advisor import factors_correlated as correlated
from gold_advisor import factors_fund_flow as fund_flow
from gold_advisor import factors_geopolitics as geopolitics
from gold_advisor import factors_policy_event as policy_event
from gold_advisor import factors_real_rate as real_rate
from gold_advisor import factors_technical as technical
from gold_advisor import factors_usd_dollar as usd_dollar

#: 因子注册表（key → 模块）——顺序即报告展示顺序
FACTOR_MODULES = [
    ("real_rate", real_rate),
    ("usd_dollar", usd_dollar),
    ("geopolitics", geopolitics),
    ("fund_flow", fund_flow),
    ("central_bank", central_bank),
    ("policy_event", policy_event),
    ("technical", technical),
    ("correlated_assets", correlated),
]


def describe_weights() -> Dict[str, float]:
    return dict(config.load_config().get("factors", {}).get("weights", {}))


def score_all(iid: str = "GC", weights: Optional[Dict[str, float]] = None,
              ctx: Optional[dict] = None) -> dict:
    """全因子打分。

    Args:
        iid: 目标标的（technical/correlated 部分用自身K线）
        weights: 覆盖默认权重
        ctx: 注入数据（透传给各因子）

    Returns:
        {as_of, iid, factors: [...8个...], total, weighted_total,
         signal, data_coverage, weights}
    """
    ctx = ctx or {}
    w_cfg = weights or describe_weights()
    results: List[dict] = []
    for key, mod in FACTOR_MODULES:
        r = mod.score(iid=iid, ctx=ctx)
        r["weight"] = float(w_cfg.get(key, 0.0))
        results.append(r)

    num = 0.0
    den = 0.0
    conf_sum = 0.0
    as_of = ""
    for r in results:
        conf = float(r.get("confidence") or 0.0)
        conf_sum += conf
        if r.get("data_ok") and conf > 0:
            num += r["score"] * r["weight"] * conf
            den += r["weight"] * conf
        d = r.get("detail") or {}
        if d.get("as_of") and not as_of:
            as_of = str(d["as_of"])
    weighted = num / den if den else 0.0
    total = round(weighted, 1)

    if total > 15:
        signal = "看多"
    elif total < -15:
        signal = "看空"
    else:
        signal = "中性"
    ok_cnt = sum(1 for r in results if r.get("data_ok"))
    return {
        "iid": iid,
        "as_of": as_of,
        "factors": results,
        "total": total,
        "weighted_total": round(weighted, 2),
        "signal": signal,
        "data_coverage": round(conf_sum / len(results), 2),
        "factors_ok": ok_cnt,
        "weights": {r["factor"]: r["weight"] for r in results},
        "disclaimer": "因子评分为量化参考，非投资建议",
    }
