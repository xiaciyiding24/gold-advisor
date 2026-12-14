#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""分周期集成预测（models_ensemble.py）

权重随周期拉长逐步从「技术动量」切换到「宏观因子观点」：
  1w: 技术40/ARIMA25/因子35 → 1y: 技术10/ARIMA20/因子70
MC bootstrap 提供分布形状（P10/P90 偏移），集成均值提供中心。
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import List, Optional

from gold_advisor import config, instruments as inst
from gold_advisor.data_prices import fetch_history
from gold_advisor import factors_engine as engine
from gold_advisor import models_arima_model as arima_model
from gold_advisor import models_garch_model as garch_model
from gold_advisor import models_monte_carlo as monte_carlo
from gold_advisor import models_technical_model as technical_model
from gold_advisor.models_horizons import HORIZON_TD, ORDER, ZH

#: (technical, arima, factor) 权重
HORIZON_WEIGHTS = {
    "1w": (0.40, 0.25, 0.35),
    "1m": (0.30, 0.30, 0.40),
    "3m": (0.20, 0.30, 0.50),
    "6m": (0.15, 0.25, 0.60),
    "1y": (0.10, 0.20, 0.70),
}

#: 因子满分 ±100 → 年化预期收益 ±15%（可配置的保守映射）
FACTOR_ANNUAL_RET = 0.15


def _prob_up(mean: float, vol: float) -> float:
    """正态近似 P(收益>0)。"""
    if vol <= 0:
        return 0.5 if mean == 0 else (1.0 if mean > 0 else 0.0)
    z = mean / (vol * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def _confidence(agreements: List[float], models_ok: int,
                factors_ok: int) -> str:
    """置信度 = 模型一致性 × 数据覆盖度。

    agreements: **同一周期内**跨模型的一致度列表（每个周期一个值）。
    历史实现把 1w~1y 五个不同尺度的收益混在一个池子里算标准差，
    量级差 1~2 个数量级 → 一致度恒为 0 → 置信度结构性恒为"低"。
    现在按周期分别计算，再取中位数聚合。
    """
    if agreements:
        s = sorted(agreements)
        mid = len(s) // 2
        agreement = (s[mid] if len(s) % 2
                     else (s[mid - 1] + s[mid]) / 2.0)
    else:
        # 可用方向模型不足 2 个，无从衡量一致性
        agreement = 0.3
    data = (models_ok / 4.0 + factors_ok / 8.0) / 2.0
    if agreement >= 0.6 and data >= 0.6:
        return "高"
    if agreement < 0.35 or data < 0.35:
        return "低"
    return "中"


def _invalidation_level(rows: List[dict], direction: str) -> Optional[float]:
    window = [r for r in rows[-20:] if r.get("low") and r.get("high")]
    if not window:
        return None
    if direction == "up":
        return round(min(r["low"] for r in window), 2)
    if direction == "down":
        return round(max(r["high"] for r in window), 2)
    return None


def run_forecast(iid: str = "GC", horizons: Optional[List[str]] = None,
                 mc_paths: Optional[int] = None,
                 ctx: Optional[dict] = None) -> dict:
    """主入口：标的 → 5 周期集成预测。任何模型失败自动降权。"""
    ctx = ctx or {}
    ins = inst.get_instrument(iid)
    horizon_list = [h for h in (horizons or ORDER)
                    if h in HORIZON_TD] or ORDER
    rows = ctx.get("klines")
    data_meta: dict = {"data_source": "ctx", "data_quality": "provided",
                       "data_as_of": ""}
    if rows is None:
        hist = fetch_history(iid, days=280)
        rows = hist.get("rows") or []
        # 数据质量必须随预测一起透出：样例假数据的结论不可用于投资决策，
        # 但模型照样会输出一个看起来很专业的方向——这是最危险的失败模式。
        data_meta = {"data_source": hist.get("source", "none"),
                     "data_quality": hist.get("data_quality", "none"),
                     "data_as_of": hist.get("as_of", "")}
    else:
        data_meta["data_as_of"] = (rows[-1].get("date", "") if rows else "")
    closes = [float(r["close"]) for r in rows if r.get("close")]
    if len(closes) < 65:
        return {"iid": iid, "ok": False,
                "error": f"K线样本不足（{len(closes)}<65）",
                "hint": "稍后重试或检查数据源"}

    spot = closes[-1]
    rets = garch_model.returns(closes)

    # 因子观点
    factor_result = ctx.get("factor_result")
    if factor_result is None:
        factor_result = engine.score_all(iid, ctx=ctx)
    factor_total = float(factor_result.get("total") or 0.0)

    # 各模型
    tech = technical_model.forecast(closes)
    ari = arima_model.forecast(closes)
    vola = garch_model.garch_vol_forecast(rets)
    paths = int(mc_paths or ctx.get("mc_paths")
                or config.load_config().get("forecast", {}).get("mc_paths",
                                                                2000))
    mc = monte_carlo.bootstrap_quantiles(rets, paths=paths,
                                         seed=ctx.get("seed", 42))

    models_ok = sum(1 for m in (tech, ari, vola, mc) if m.get("ok"))
    factors_ok = int(factor_result.get("factors_ok", 0) or 0)
    horizons_out = {}
    agreements: List[float] = []
    for h in horizon_list:
        td = HORIZON_TD[h]
        ests = {}   # 模型名 → 预期收益(算术)
        if tech.get("ok"):
            ests["technical"] = tech["by_horizon"].get(h, {}).get("ret", 0.0)
        if ari.get("ok") and h in ari["by_horizon"]:
            ests["arima"] = math.exp(min(ari["by_horizon"][h]["ret"], 1.0)) - 1.0
        # 因子观点 → 周期收益
        # 因子数据全缺时不得让"幽灵零因子"吃掉权重：历史实现无条件写入
        # factor 项（factor_total=0），但分母仍累加其权重，导致技术/ARIMA
        # 的信号被系统性稀释（1y 因子权重 0.70 → 预期收益被摊到 30%）。
        factor_effective = False
        if factors_ok > 0:
            ests["factor"] = (factor_total / 100.0 * FACTOR_ANNUAL_RET
                              * (td / 252.0))
            factor_effective = True

        w_tech, w_ari, w_fact = HORIZON_WEIGHTS[h]
        w_map = {"technical": w_tech, "arima": w_ari, "factor": w_fact}
        num = den = 0.0
        for name, est in ests.items():
            w = w_map[name]
            num += est * w
            den += w
        mean_h = num / den if den else 0.0

        vol_h = (vola.get("by_horizon", {}).get(h, {}).get("vol")
                 or 0.01 * math.sqrt(td))
        q = mc.get(h) or {}
        q10 = q.get("q10", -1.65 * vol_h)
        q50 = q.get("q50", 0.0)
        q90 = q.get("q90", 1.65 * vol_h)

        # MC 分位是**对数收益**偏移，mean_h 是**算术**收益，二者不能直接
        # 相加（历史实现直接加，导致长周期 P90 系统性高估约 3pp）。
        # 统一在对数空间合成：log(1+mean_h) + q → 再还原为算术收益。
        log_center = math.log1p(max(mean_h, -0.99))
        p10_pct = round((math.exp(log_center + q10) - 1.0) * 100, 2)
        p50_pct = round((math.exp(log_center + q50) - 1.0) * 100, 2)
        p90_pct = round((math.exp(log_center + q90) - 1.0) * 100, 2)
        prob = round(_prob_up(mean_h, vol_h), 3)
        if prob >= 0.55:
            direction = "up"
        elif prob <= 0.45:
            direction = "down"
        else:
            direction = "neutral"

        # 同一周期内跨模型一致性（阈值按该周期波动缩放）
        rets_h = []
        if tech.get("ok"):
            rets_h.append(ests.get("technical", 0.0))
        if ari.get("ok") and h in ari.get("by_horizon", {}):
            rets_h.append(ests.get("arima", 0.0))
        if len(rets_h) >= 2:
            m_h = sum(rets_h) / len(rets_h)
            sd_h = math.sqrt(sum((r - m_h) ** 2 for r in rets_h)
                             / len(rets_h))
            thresh = max(0.01, 0.5 * vol_h)
            agreements.append(1.0 - min(sd_h / thresh, 1.0))

        horizons_out[h] = {
            "zh": ZH[h], "trading_days": td,
            "expected_ret_pct": round(mean_h * 100, 2),
            "p10_pct": p10_pct, "p50_pct": p50_pct, "p90_pct": p90_pct,
            "prob_up": prob, "direction": direction,
            "vol_pct": round(vol_h * 100, 2),
            "target_range": [round(spot * (1 + p10_pct / 100), 2),
                             round(spot * (1 + p90_pct / 100), 2)],
            "model_ests": {k: round(v * 100, 2) for k, v in ests.items()},
            "weights": {k: v for k, v in w_map.items() if k in ests},
            "factor_effective": factor_effective,
        }

    # 1y 主口径方向作为整体方向
    main = horizons_out.get("1y") or horizons_out[horizon_list[-1]]
    fc = {
        "iid": iid, "name": ins["name"],
        "currency": ins.get("currency", ""),
        "ok": True,
        "as_of": rows[-1]["date"],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "spot": round(spot, 3),
        **data_meta,
        "factor_total": factor_total,
        "factor_signal": factor_result.get("signal", "中性"),
        "factor_detail": factor_result.get("factors", []),
        "factors_ok": factor_result.get("factors_ok", 0),
        "models_ok": models_ok,
        "model_meta": {
            "arima_order": ari.get("order"), "arima_ok": ari.get("ok", False),
            "vol_method": vola.get("method"),
            "daily_vol": vola.get("daily_vol"),
            "mc_paths": paths if mc.get("1w") else 0,
            "factor_effective": bool(factors_ok > 0),
        },
        "horizons": horizons_out,
        "direction": main["direction"],
        "confidence": _confidence(agreements, models_ok,
                                  factor_result.get("factors_ok", 0)),
        "invalidation": {
            "level": _invalidation_level(rows, main["direction"]),
            "note": ("跌破近期低点则看多逻辑失效" if main["direction"] == "up"
                     else "突破近期高点则看空逻辑失效"
                     if main["direction"] == "down" else "方向中性，无失效位"),
        },
        "methodology": ("技术动量外推+ARIMA+GARCH/EWMA波动率+块bootstrap"
                        "MonteCarlo+八因子观点，按周期加权集成；"
                        "输出P10/P50/P90区间与上涨概率，非投资建议"),
        "disclaimer": "量化预测存在不确定性，区间为概率参考而非承诺",
    }
    return fc
