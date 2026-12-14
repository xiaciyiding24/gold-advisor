#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.2.0 bug 回归测试：回测 off-by-one + merge_with_live OHLC 保护。"""
from gold_advisor import data_price_store as ps
from gold_advisor import models_backtest as bt


def test_backtest_counts_all_folds():
    """修复前最后一折恒被丢弃（n==folds_eff-1）；修复后逐折全评。"""
    # momentum 无重依赖，构造足够长的确定性序列
    closes = [100 + (i % 7) * 0.5 + (i % 5) * 0.3 for i in range(401)]
    for folds in (2, 3, 6):
        r = bt.backtest_model(closes, "momentum", "1w", folds=folds)
        assert r["n"] == folds, (folds, r["n"])


def test_backtest_folds_eff_two_not_single_sample():
    """folds_eff==2 时修复前只测 1 折（单样本命中率），修复后应有 2 个样本。"""
    closes = [100 + (i % 6) * 0.7 for i in range(200)]
    r = bt.backtest_model(closes, "momentum", "1w", folds=2)
    assert r["n"] >= 2


def test_merge_with_live_preserves_full_ohlc(tmp_path):
    """close-only live 行不得把已存在的完整 OHLC 归零。"""
    db = str(tmp_path / "g.db")
    ps.upsert_rows("XX", [{"date": "2026-10-01", "open": 600, "high": 610,
                           "low": 590, "close": 605, "vol": 100}],
                   source="full", db_path=db)
    # 仅带 close 的 live 行（模拟部分行情源）
    ps.merge_with_live("XX", live_rows=[{"date": "2026-10-01", "close": 606}],
                       db_path=db)
    row = next(r for r in ps.get_history("XX", db_path=db)
               if r["date"] == "2026-10-01")
    assert row["open"] == 600 and row["high"] == 610 and row["low"] == 590
    assert row["close"] == 605  # 保留原完整行，未被覆盖


def test_merge_with_live_still_adds_new_dates(tmp_path):
    """保护不影响新日期入库。"""
    db = str(tmp_path / "g2.db")
    ps.upsert_rows("YY", [{"date": "2026-10-01", "open": 600, "high": 610,
                           "low": 590, "close": 605, "vol": 100}],
                   source="full", db_path=db)
    r = ps.merge_with_live("YY", live_rows=[
        {"date": "2026-10-01", "close": 606},          # 旧日期，缺 OHLC → 跳过
        {"date": "2026-10-02", "open": 610, "high": 620,
         "low": 605, "close": 615, "vol": 120},        # 新日期 → 入库
    ], db_path=db)
    assert r["new"] == 1
    dates = {x["date"] for x in ps.get_history("YY", db_path=db)}
    assert dates == {"2026-10-01", "2026-10-02"}
