#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""央行购金因子（factors_central_bank.py）

数据: data/central_bank_gold.csv（随包年度净购金，WGC 口径，可重跑
  scripts/build_long_history.py 更新）。
逻辑: 最新年度净购金 vs 前5年均值；>500吨的强购金周期给基础加成。
年度数据天然滞后，置信度设 0.55 并在 note 说明口径。
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import List, Optional

from gold_advisor.factors_base import clamp

FACTOR = "central_bank"
NAME = "央行购金"

CB_CSV = Path(__file__).resolve().parents[1] / "data" / "central_bank_gold.csv"


def load_purchases() -> List[dict]:
    """→ [{year(int), tonnes(float)}] 升序。"""
    try:
        lines = CB_CSV.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    reader = csv.DictReader(lines)
    for r in reader:
        if r.get("record_type") != "world_net_purchase":
            continue
        try:
            rows.append({"year": int(r["key"]),
                         "tonnes": float(r["value_tonnes"])})
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort(key=lambda x: x["year"])
    return rows


def score(iid: str = "GC", ctx: Optional[dict] = None) -> dict:
    ctx = ctx or {}
    rows = ctx.get("cb_purchases") or load_purchases()
    if len(rows) < 6:
        return {"factor": FACTOR, "name": NAME, "score": 0, "weight": None,
                "confidence": 0.0, "data_ok": False,
                "note": "央行购金数据缺失", "detail": {}}
    last = rows[-1]
    base5 = [r["tonnes"] for r in rows[-6:-1]]
    avg5 = sum(base5) / len(base5)
    ratio = last["tonnes"] / avg5 if avg5 else 1.0
    s_ratio = clamp((ratio - 1.0) * 60.0, -40.0, 60.0)
    s_floor = 20.0 if last["tonnes"] >= 500 else (
        -15.0 if last["tonnes"] < 200 else 0.0)
    total = clamp(s_ratio * 0.6 + s_floor * 0.4)
    return {"factor": FACTOR, "name": NAME, "score": round(total, 1),
            "weight": None, "confidence": 0.55, "data_ok": True,
            "detail": {"latest_year": last["year"],
                       "latest_tonnes": last["tonnes"],
                       "avg5_tonnes": round(avg5, 1),
                       "ratio": round(ratio, 2),
                       "score_ratio": round(s_ratio, 1),
                       "score_floor": s_floor},
            "note": (f"{last['year']}年世界央行净购金 {last['tonnes']:.0f} 吨"
                     f"（前5年均值 {avg5:.0f} 吨），"
                     f"官方部门{'持续' if total > 10 else '边际'}"
                     f"{'增持' if total > 10 else '观望'}；年度口径偏滞后")}
