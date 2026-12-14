#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 sample/ mock 数据（make_samples.py）

确定性随机游走（固定种子），形状与真实接口一致，供离线测试与
网络全挂时的降级层使用。改后重跑本脚本即可。
"""
from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample"

# 标的 → (起始价, 年化波动率, 年化漂移, 币种)
SPECS = {
    "XAU": (2600.0, 0.14, 0.15),
    "GC": (2620.0, 0.15, 0.15),
    "SHFE_AU": (610.0, 0.15, 0.15),
    "SGE_AU9999": (605.0, 0.14, 0.15),
    "ETF_518880": (7.4, 0.14, 0.15),
    "ETF_159937": (7.1, 0.14, 0.15),
    "ETF_159934": (7.2, 0.14, 0.15),
    "GLD": (240.0, 0.14, 0.15),
    "GOLD_STOCK_INDEX": (1450.0, 0.28, 0.20),
    "GOLD_STOCK_ETF": (1.15, 0.30, 0.20),
    "GDX": (38.0, 0.32, 0.20),
    "USDCNY": (7.15, 0.03, 0.0),
    "DXY": (103.0, 0.07, 0.0),
    "VIX": (16.0, 0.85, 0.0),
    "SPX": (5600.0, 0.15, 0.10),
    "SILVER": (31.0, 0.25, 0.15),
    "WTI": (72.0, 0.35, 0.0),
}
DAYS = 260


def gen_klines(price0: float, vol: float, drift: float, days: int,
               seed: int) -> list:
    rng = random.Random(seed)
    daily_vol = vol / math.sqrt(252)
    daily_drift = drift / 252
    rows = []
    p = price0 / (1 + drift)  # 终点约回到 price0
    d0 = date.today() - timedelta(days=int(days * 1.45))
    cur = d0
    for _ in range(days):
        while cur.weekday() >= 5:  # 跳过周末
            cur += timedelta(days=1)
        shock = rng.gauss(0, daily_vol)
        op = p
        p = max(p * (1 + daily_drift + shock), price0 * 0.3)
        hi = max(op, p) * (1 + abs(rng.gauss(0, daily_vol / 2)))
        lo = min(op, p) * (1 - abs(rng.gauss(0, daily_vol / 2)))
        rows.append({"date": cur.isoformat(), "open": round(op, 3),
                     "high": round(hi, 3), "low": round(lo, 3),
                     "close": round(p, 3), "vol": rng.randint(1e4, 5e5)})
        cur += timedelta(days=1)
    return rows


def main() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    for i, (iid, (p0, vol, drift)) in enumerate(SPECS.items()):
        rows = gen_klines(p0, vol, drift, DAYS, seed=42 + i)
        path = SAMPLE_DIR / f"hist_{iid}.json"
        path.write_text(json.dumps({"instrument": iid, "rows": rows},
                                   ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(f"OK {path.name} ({len(rows)} rows)")

    # FRED 序列 mock（DFII10 实际利率 / CPI 月度）
    rng = random.Random(7)
    fred = {"DFII10": [round(1.2 + rng.gauss(0, 0.25), 3) for _ in range(120)],
            "CPIAUCSL": [round(300 + j * 0.25 + rng.gauss(0, 0.2), 1)
                         for j in range(120)]}
    (SAMPLE_DIR / "fred_series.json").write_text(
        json.dumps(fred, ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK fred_series.json")

    # SPDR 持仓 mock（吨，缓慢爬升）
    holdings = [{"date": (date.today() - timedelta(days=30 - j)).isoformat(),
                 "tonnes": round(1010 + j * 0.8 + rng.gauss(0, 1.5), 2),
                 "nav": None} for j in range(30)]
    (SAMPLE_DIR / "spdr_gld_holdings.json").write_text(
        json.dumps(holdings, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("OK spdr_gld_holdings.json")

    # GPR 指数 mock
    gpr = [{"month": f"2025-{m:02d}" if m <= 12 else f"2026-{m - 12:02d}",
            "gpr": round(110 + rng.gauss(0, 20), 1),
            "gprt": round(8 + rng.gauss(0, 2), 1),
            "gprc": round(10 + rng.gauss(0, 2), 1)}
           for m in range(1, 21)]
    (SAMPLE_DIR / "gpr_index.json").write_text(
        json.dumps(gpr, ensure_ascii=False, indent=1), encoding="utf-8")
    print("OK gpr_index.json")


if __name__ == "__main__":
    main()
