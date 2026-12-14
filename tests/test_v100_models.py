#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 预测模型测试：周期表/技术/ARIMA/GARCH/MC/集成/回测。"""
import math

from gold_advisor import models_arima_model as arima_model
from gold_advisor import models_backtest as backtest
from gold_advisor import models_ensemble as ensemble
from gold_advisor import models_garch_model as garch_model
from gold_advisor import models_monte_carlo as monte_carlo
from gold_advisor import models_technical_model as technical_model
from gold_advisor.models_horizons import HORIZON_DAYS, HORIZON_TD, ORDER, ZH


def _series(n=260, drift=0.0004, vol=0.008, start=2600.0, seed=7):
    import random
    rng = random.Random(seed)
    closes = [start]
    for _ in range(n - 1):
        closes.append(max(closes[-1] * (1 + drift + rng.gauss(0, vol)),
                          start * 0.5))
    return closes


def _klines(closes):
    return [{"date": f"2026-01-{(i % 28) + 1:02d}", "open": c,
             "high": c * 1.01, "low": c * 0.99, "close": c, "vol": 1}
            for i, c in enumerate(closes)]


# ── 周期表 ──

def test_horizon_tables():
    assert ORDER == ["1w", "1m", "3m", "6m", "1y"]
    assert HORIZON_TD["1w"] == 5 and HORIZON_TD["1y"] == 252
    assert HORIZON_DAYS["6m"] == 182
    assert set(ZH) == set(ORDER)


# ── 技术模型 ──

def test_technical_uptrend_positive():
    out = technical_model.forecast(_series(drift=0.0015, seed=3))
    assert out["ok"]
    assert out["by_horizon"]["1w"]["ret"] > 0
    # 半衰: 周期越长单位贡献越低
    assert out["by_horizon"]["1y"]["ret"] < out["by_horizon"]["1m"]["ret"] * 8


def test_technical_downtrend_negative():
    out = technical_model.forecast(_series(drift=-0.0015, seed=4))
    assert out["ok"]
    assert out["by_horizon"]["1m"]["ret"] < 0


def test_technical_insufficient():
    assert not technical_model.forecast([1.0] * 50)["ok"]


def test_daily_vol_positive():
    v = technical_model.daily_vol(_series(vol=0.02))
    assert 0.005 < v < 0.2


# ── ARIMA ──

def test_arima_runs_and_outputs():
    out = arima_model.forecast(_series(n=200, seed=5))
    if out["ok"]:  # statsmodels 可用时必须覆盖5周期
        assert set(out["by_horizon"]) == set(ORDER)
        assert "order" in out
        for h in ORDER:
            assert -0.5 <= out["by_horizon"][h]["ret"] <= 0.5
    else:
        assert out["by_horizon"] == {}


def test_arima_insufficient():
    assert not arima_model.forecast([100.0] * 50)["ok"]


# ── GARCH/EWMA ──

def test_garch_or_ewma_ok():
    rets = garch_model.returns(_series(vol=0.012, seed=6))
    out = garch_model.garch_vol_forecast(rets)
    assert out["ok"]
    assert out["method"] in ("garch", "ewma")
    assert out["daily_vol"] > 0
    # 周期越长波动率越大（√t 法则近似）
    assert out["by_horizon"]["1y"]["vol"] > out["by_horizon"]["1w"]["vol"]
    ratio = out["by_horizon"]["1y"]["vol"] / out["by_horizon"]["1w"]["vol"]
    assert 5.0 < ratio < 12.0  # 理论 √(252/5)≈7.1


def test_garch_insufficient():
    assert not garch_model.garch_vol_forecast([0.01] * 10)["ok"]


def test_ewma_extreme_vol_regime():
    calm = [0.005] * 100
    wild = [0.03] * 100
    assert garch_model.ewma_vol(wild) > garch_model.ewma_vol(calm) * 3


# ── Monte Carlo ──

def test_mc_quantiles_shape():
    rets = garch_model.returns(_series(vol=0.01, seed=8))
    q = monte_carlo.bootstrap_quantiles(rets, paths=300, seed=1)
    assert q["1w"], "应有1w分位"
    assert q["1w"]["q10"] < q["1w"]["q50"] < q["1w"]["q90"]
    # 长周期分布更宽
    assert (q["1y"]["q90"] - q["1y"]["q10"]) > \
        (q["1w"]["q90"] - q["1w"]["q10"])


def test_mc_insufficient():
    assert monte_carlo.bootstrap_quantiles([0.01] * 30) == {
        h: {} for h in ORDER}


def test_mc_zero_drift_centered():
    """回归测试（双保险）：
    ① 历史坑——math_log 曾把负收益日全部过滤，bootstrap 只采样上涨日；
    ② 设计坑——MC 分位曾保留样本漂移，与集成 mean_h 双重计入。
    两者都会把 1y 区间推到 +180%+。去均值化后 q50 必须恒为 0 附近。
    """
    import random
    rng = random.Random(3)
    rets = [rng.gauss(0.001, 0.008) for _ in range(300)]  # 带正漂移的样本
    q = monte_carlo.bootstrap_quantiles(rets, paths=400, seed=5)
    # 去均值后中位 ≈ 0（容差只覆盖中位数抽样误差，钓系统性偏差足够）
    assert abs(q["1w"]["q50"]) < 0.005
    assert abs(q["1y"]["q50"]) < 0.01
    assert q["1w"]["q10"] < 0 < q["1w"]["q90"]


def test_mc_negative_days_preserved():
    """含大跌日的序列：q10 必须显著为负（负收益未被过滤）。"""
    rets = [0.002] * 100 + [-0.02] * 100
    q = monte_carlo.bootstrap_quantiles(rets, paths=300, seed=7)
    assert q["1w"]["q10"] < -0.01  # 大跌日能被采样到


# ── 集成 ──

def test_run_forecast_structure_offline():
    fc = ensemble.run_forecast("GC", mc_paths=200)
    assert fc["ok"]
    assert fc["iid"] == "GC" and fc["spot"] > 0
    assert set(fc["horizons"]) == set(ORDER)
    for h, hd in fc["horizons"].items():
        assert hd["zh"] == ZH[h]
        assert hd["p10_pct"] <= hd["p50_pct"] + 1e-9 <= hd["p90_pct"] + 2e-9 \
            or hd["p10_pct"] <= hd["p90_pct"]
        assert 0.0 <= hd["prob_up"] <= 1.0
        assert hd["direction"] in ("up", "down", "neutral")
        assert hd["target_range"][0] <= hd["target_range"][1]
    assert fc["confidence"] in ("高", "中", "低")
    assert fc["direction"] in ("up", "down", "neutral")
    assert fc["invalidation"]["level"] is None or fc["invalidation"]["level"] > 0


def test_run_forecast_with_ctx_uptrend():
    closes = _series(drift=0.002, vol=0.006, seed=9)
    fc = ensemble.run_forecast("GC", mc_paths=200, ctx={
        "klines": _klines(closes),
        "factor_result": {"total": 40.0, "signal": "看多", "factors_ok": 8},
        "seed": 1,
    })
    h1m = fc["horizons"]["1m"]
    assert h1m["expected_ret_pct"] > 0
    assert h1m["direction"] == "up"
    assert h1m["prob_up"] > 0.55
    # 因子看多 40 分 → 1y 权重 0.7 → 1y 预期应显著为正
    assert fc["horizons"]["1y"]["expected_ret_pct"] > 1.0


def test_run_forecast_downtrend_direction():
    closes = _series(drift=-0.003, vol=0.005, seed=10)
    fc = ensemble.run_forecast("GC", mc_paths=200, ctx={
        "klines": _klines(closes),
        "factor_result": {"total": -60.0, "signal": "看空", "factors_ok": 8},
        "seed": 2,
    })
    assert fc["horizons"]["1m"]["direction"] == "down"
    assert fc["horizons"]["1m"]["expected_ret_pct"] < 0
    # 失效位: 看空 → 近20日高点
    assert fc["invalidation"]["level"] == \
        round(max(r["high"] for r in _klines(closes)[-20:]), 2)


def test_run_forecast_horizon_subset():
    fc = ensemble.run_forecast("GC", horizons=["1w", "1y"], mc_paths=100)
    assert set(fc["horizons"]) == {"1w", "1y"}


def test_run_forecast_insufficient_data():
    fc = ensemble.run_forecast("GC", ctx={"klines": _klines([1.0] * 30)})
    assert not fc["ok"] and "error" in fc


def test_horizon_weights_shift_to_factor():
    w1w = ensemble.HORIZON_WEIGHTS["1w"]
    w1y = ensemble.HORIZON_WEIGHTS["1y"]
    assert w1w[0] > w1y[0]   # 技术权重递减
    assert w1w[2] < w1y[2]   # 因子权重递增
    for w in ensemble.HORIZON_WEIGHTS.values():
        assert abs(sum(w) - 1.0) < 1e-9


# ── 回测 ──

def test_backtest_technical():
    closes = _series(n=400, drift=0.0008, seed=11)
    out = backtest.backtest_model(closes, "technical", "1m", folds=5)
    assert out["n"] >= 3
    assert out["hit_rate"] is not None and 0 <= out["hit_rate"] <= 1
    assert out["mae_pct"] is not None


def test_backtest_insufficient():
    out = backtest.backtest_model([100.0] * 100, "technical", "1m", folds=6)
    assert out["n"] == 0 and "样本不足" in out["error"]


def test_backtest_compare():
    closes = _series(n=400, seed=12)
    outs = backtest.backtest_ensemble_inputs(closes, "1m", folds=4)
    assert set(outs) == {"technical", "momentum"}
    assert all(o["n"] >= 1 for o in outs.values())


def test_backtest_unknown_model():
    try:
        backtest.backtest_model(_series(), "nope", "1m", folds=3)
        assert False, "应抛 ValueError"
    except ValueError:
        pass
