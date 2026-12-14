#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.1.0 回测增强测试：ensemble回测/多周期矩阵/自动折减/结果落库/CLI。"""
import gold_cli
from gold_advisor import data_price_store as price_store
from gold_advisor import kb_forecast_store as forecast_store
from gold_advisor import models_arima_model as arima_model
from gold_advisor import models_backtest as backtest
from gold_advisor.models_horizons import ORDER


def _series(n=420, drift=0.0008, vol=0.009, start=2600.0, seed=21):
    import random
    rng = random.Random(seed)
    closes = [start]
    for _ in range(n - 1):
        closes.append(max(closes[-1] * (1 + drift + rng.gauss(0, vol)),
                          start * 0.5))
    return closes


def test_arima_fast_orders_param():
    closes = _series(n=200, seed=3)
    out = arima_model.forecast(closes, orders=[(1, 1, 1)])
    if out.get("ok"):
        assert tuple(out["order"]) == (1, 1, 1)


def test_backtest_ensemble_runs():
    closes = _series(n=300, seed=5)
    o = backtest.backtest_model(closes, "ensemble", "1m", folds=4)
    assert o["n"] >= 2
    assert o["hit_rate"] is not None and 0.0 <= o["hit_rate"] <= 1.0
    assert o["mae_pct"] is not None


def test_backtest_ensemble_and_tech_both_produce():
    closes = _series(n=300, drift=-0.001, seed=7)
    e = backtest.backtest_model(closes, "ensemble", "1m", folds=4)
    t = backtest.backtest_model(closes, "technical", "1m", folds=4)
    assert e["n"] >= 1 and t["n"] >= 1


def test_backtest_folds_auto_reduction():
    closes = _series(n=200, seed=9)
    # 1y 需要 252*2+90=594 点 → 200 点必然不足
    o = backtest.backtest_model(closes, "technical", "1y", folds=6)
    assert o["n"] == 0 and "样本不足" in o["error"]
    # 1w 只需 5*2+90=100 点 → 折数自动降到可用值但仍能跑
    o2 = backtest.backtest_model(closes, "technical", "1w", folds=50)
    assert o2["n"] >= 2
    assert o2.get("folds_reduced_to", 50) < 50


def test_backtest_report_matrix():
    closes = _series(n=320, seed=11)
    rep = backtest.backtest_report(closes, folds=3,
                                   horizons=["1w", "1m"],
                                   models=("technical", "ensemble"))
    assert set(rep) == {"1w", "1m"}
    assert set(rep["1w"]) == {"technical", "ensemble"}
    assert rep["1w"]["technical"]["n"] >= 1


def test_report_to_rows_filters_empty():
    closes = _series(n=200, seed=13)
    rep = backtest.backtest_report(closes, folds=3,
                                   horizons=["1w", "1y"],
                                   models=("technical",))
    rows = backtest.report_to_rows(rep, "GC")
    # 1y 样本不足 → 只有 1w 行
    assert rows and all(r["horizon"] == "1w" for r in rows)
    assert rows[0]["iid"] == "GC"


def test_backtest_save_and_recent_roundtrip():
    closes = _series(n=250, seed=15)
    rep = backtest.backtest_report(closes, folds=3,
                                   horizons=["1w", "1m"],
                                   models=("technical", "ensemble"))
    rows = backtest.report_to_rows(rep, "GC")
    n = forecast_store.save_backtest_rows(rows)
    assert n == len(rows)
    got = forecast_store.recent_backtests(iid="GC")
    assert len(got) >= n
    assert got[0]["model"] in ("technical", "ensemble")
    assert got[0]["hit_rate"] is None or 0 <= got[0]["hit_rate"] <= 1


def test_backtest_unknown_model_and_horizon():
    closes = _series(n=200, seed=17)  # 够 1m 折减后运行，才会触达模型校验
    try:
        backtest.backtest_model(closes, "nope", "1m", folds=2)
        assert False, "应抛 ValueError"
    except ValueError:
        pass
    o = backtest.backtest_model(closes, "technical", "2w", folds=3)
    assert "未知周期" in o["error"]


def test_backtest_uses_price_store_history():
    """回测数据源：本地价格库（模拟每日累积后的长历史）。"""
    import datetime as dt
    d0 = dt.date(2025, 1, 1)
    rows = [{"date": (dt.date.fromordinal(d0.toordinal() + i)).isoformat(),
             "open": 2500 + i, "high": 2510 + i, "low": 2490 + i,
             "close": 2500 + i, "vol": 100} for i in range(300)]
    price_store.upsert_rows("GC", rows)
    hist = price_store.get_history("GC")
    closes = [r["close"] for r in hist]
    o = backtest.backtest_model(closes, "technical", "1m", folds=3)
    assert o["n"] >= 1


def test_cli_backtest_all_horizons(capsys):
    gold_cli.main(["backtest", "--instruments", "GC", "--horizon", "all",
                   "--models", "technical,ensemble", "--folds", "3",
                   "--save"])
    out = capsys.readouterr().out
    assert "1w" in out and "1m" in out
    # sample 只有 260 行 → 1y 必然样本不足，应优雅提示
    assert "样本不足" in out or "折减" in out
    assert "已落库" in out
    assert forecast_store.recent_backtests(iid="GC")


def test_cli_backtest_single_horizon(capsys):
    gold_cli.main(["backtest", "--instruments", "XAU", "--horizon", "1w",
                   "--models", "technical", "--folds", "4"])
    out = capsys.readouterr().out
    assert "回测" in out and "命中率" in out


def test_cli_backtest_unknown_instrument(capsys):
    gold_cli.main(["backtest", "--instruments", "NOTREAL",
                   "--horizon", "1w"])
    out = capsys.readouterr().out
    assert "可用标的" in out
