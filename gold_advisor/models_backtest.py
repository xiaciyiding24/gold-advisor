#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""walk-forward 回测（models_backtest.py）

滚动训练窗口 → 预测 horizon → 与实现收益对比：
  方向命中率（sign match）+ 预测收益 MAE。
模型: technical / momentum / arima(fast) / ensemble。

诚实约束（见 references/daily-ops.md）:
  - ensemble 回测 = 技术+ARIMA 按周期权重重归一（因子观点需要历史
    宏观截面，无法逐日重放，不参与回测）；
  - folds 自动折减：样本不足时长周期自动减少折数（<2 折报样本不足）；
  - 回测结果可落库（forecast_store.backtest_stats）供跨日对比。
"""
from __future__ import annotations

import math
from typing import List, Optional

from gold_advisor import models_technical_model as technical_model
from gold_advisor import hitrule
from gold_advisor.models_ensemble import HORIZON_WEIGHTS
from gold_advisor.models_horizons import HORIZON_TD, ORDER

_ARIMA_FAST_ORDERS = [(1, 1, 1)]
_MIN_TRAIN = 90  # walk-forward 最少训练样本


def _predict(closes: List[float], model: str, h: str) -> Optional[float]:
    if model == "technical":
        out = technical_model.forecast(closes)
        return out["by_horizon"].get(h, {}).get("ret") if out.get("ok") else None
    if model == "momentum":
        if len(closes) < 25:
            return None
        base = closes[-1 - 20]
        mom = closes[-1] / base - 1.0 if base else 0.0
        return mom * min(HORIZON_TD[h] / 20.0, 6.0) * 0.5
    if model == "arima":
        from gold_advisor import models_arima_model as arima_model
        out = arima_model.forecast(closes, orders=_ARIMA_FAST_ORDERS)
        if out.get("ok") and h in out["by_horizon"]:
            return math.exp(min(out["by_horizon"][h]["ret"], 1.0)) - 1.0
        return None
    if model == "ensemble":
        # 技术 + ARIMA(fast)，因子观点不可回放 → 权重重归一
        ests = {}
        tech = technical_model.forecast(closes)
        if tech.get("ok"):
            ests["technical"] = tech["by_horizon"].get(h, {}).get("ret", 0.0)
        from gold_advisor import models_arima_model as arima_model
        ari = arima_model.forecast(closes, orders=_ARIMA_FAST_ORDERS)
        if ari.get("ok") and h in ari["by_horizon"]:
            ests["arima"] = math.exp(
                min(ari["by_horizon"][h]["ret"], 1.0)) - 1.0
        if not ests:
            return None
        w_t, w_a, _w_f = HORIZON_WEIGHTS[h]
        w_map = {"technical": w_t, "arima": w_a}
        num = sum(ests[k] * w_map[k] for k in ests)
        den = sum(w_map[k] for k in ests)
        return num / den if den else None
    raise ValueError(f"未知回测模型: {model}")


def _effective_folds(closes: List[float], horizon: str,
                     folds: int) -> int:
    """样本不足时自动减少折数（每折需要 td 个前瞻交易日）。"""
    td = HORIZON_TD[horizon]
    avail = (len(closes) - _MIN_TRAIN) // td
    return min(int(folds), avail)


def backtest_model(closes: List[float], model: str = "technical",
                   horizon: str = "1m", folds: int = 6) -> dict:
    """walk-forward 回测。→ {model, horizon, n, hits, hit_rate, mae_pct}"""
    if horizon not in HORIZON_TD:
        return {"model": model, "horizon": horizon, "n": 0, "hits": 0,
                "hit_rate": None, "mae_pct": None,
                "error": f"未知周期: {horizon}"}
    td = HORIZON_TD[horizon]
    folds_eff = _effective_folds(closes, horizon, folds)
    if folds_eff < 2:
        need = td * 2 + _MIN_TRAIN
        return {"model": model, "horizon": horizon, "n": 0, "hits": 0,
                "hit_rate": None, "mae_pct": None,
                "error": f"样本不足（需{need}点，有{len(closes)}；"
                         f"folds 已自动折减至{folds_eff}）"}
    hits = 0
    n = 0
    abs_errs = []
    for i in range(folds_eff):
        # end 从最早可测窗口递增到 len-td（最新 td 根K线），逐折恰好 folds_eff 次
        end = len(closes) - (folds_eff - i) * td
        train = closes[:end]
        actual_win = closes[end:end + td]
        if len(actual_win) < td:
            break
        pred = _predict(train, model, horizon)
        if pred is None:
            continue
        realized = actual_win[-1] / train[-1] - 1.0
        # 统一命中口径（与存证口径同一套规则）：
        # 预测恰好 0 → 无方向判断 → **不计入样本**（旧口径会给白送命中）
        judge = hitrule.judge_hit(None, realized * 100.0,
                                  predicted_ret_pct=pred * 100.0,
                                  horizon=horizon)
        if judge is None:
            continue
        n += 1
        hits += judge
        abs_errs.append(abs(pred - realized))
    out = {"model": model, "horizon": horizon, "n": n, "hits": hits,
           "hit_rate": round(hits / n, 3) if n else None,
           "mae_pct": round(sum(abs_errs) / len(abs_errs) * 100, 2)
           if abs_errs else None}
    if folds_eff < folds:
        out["folds_reduced_to"] = folds_eff
    return out


def backtest_report(closes: List[float], folds: int = 6,
                    horizons: Optional[List[str]] = None,
                    models=("technical", "arima", "ensemble")) -> dict:
    """多周期 × 多模型回测矩阵。→ {horizon: {model: {...}}}"""
    return {h: {m: backtest_model(closes, m, h, folds)
                for m in models}
            for h in (horizons or ORDER)}


def report_to_rows(report: dict, iid: str) -> List[dict]:
    """回测矩阵 → 落库行（供 forecast_store.save_backtest_rows）。"""
    rows = []
    for h, by_model in (report or {}).items():
        for m, r in by_model.items():
            if r.get("n"):
                rows.append({"iid": iid, "horizon": h, "model": m,
                             "n": r["n"], "hits": r["hits"],
                             "hit_rate": r.get("hit_rate"),
                             "mae_pct": r.get("mae_pct")})
    return rows


def backtest_ensemble_inputs(closes: List[float], horizon: str = "1m",
                             folds: int = 6) -> dict:
    """对比回测：technical vs momentum 基准（兼容 v1.0 调用）。"""
    return {"technical": backtest_model(closes, "technical", horizon, folds),
            "momentum": backtest_model(closes, "momentum", horizon, folds)}
