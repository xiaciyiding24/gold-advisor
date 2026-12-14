#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 预测存证与命中率跟踪测试。"""
from datetime import datetime, timedelta

from gold_advisor import kb_forecast_store as store


def _fc(iid="GC", spot=2700.0, direction="up", ret=1.2):
    return {
        "iid": iid, "name": "COMEX黄金期货", "currency": "USD",
        "as_of": "2026-09-01", "spot": spot,
        "factor_total": 25.0, "confidence": "中",
        "generated_at": "2026-09-01T10:00:00",
        "horizons": {
            "1w": {"direction": direction, "prob_up": 0.62,
                   "expected_ret_pct": ret, "p10_pct": -1.0,
                   "p50_pct": ret, "p90_pct": 3.0, "zh": "未来1周",
                   "trading_days": 5, "vol_pct": 1.2,
                   "target_range": [2673.0, 2781.0], "model_ests": {},
                   "weights": {}},
            "1m": {"direction": "neutral", "prob_up": 0.5,
                   "expected_ret_pct": 0.3, "p10_pct": -2.5,
                   "p50_pct": 0.3, "p90_pct": 4.0, "zh": "未来1个月",
                   "trading_days": 21, "vol_pct": 3.0,
                   "target_range": [2632.0, 2808.0], "model_ests": {},
                   "weights": {}},
        },
    }


def test_save_and_recent():
    fid = store.save_forecast(_fc())
    assert fid > 0
    rows = store.recent_forecasts()
    assert len(rows) == 2  # 每周期一行
    assert {r["horizon"] for r in rows} == {"1w", "1m"}
    row_1w = next(r for r in rows if r["horizon"] == "1w")
    assert row_1w["direction"] == "up"
    assert row_1w["mature_at"].startswith("2026-09-08")  # +7天


def test_due_and_resolve_cycle():
    fc = _fc()
    # 回填 created_at 为 10 天前 → 1w 已到期、1m 未到期
    back = (datetime.now() - timedelta(days=10)).isoformat(
        timespec="seconds")
    store.save_forecast(fc, judgment="测试预测", created_at=back)
    due = store.due_forecasts()
    due_1w = [d for d in due if d["horizon"] == "1w"]
    assert len(due_1w) == 1
    assert not [d for d in due if d["horizon"] == "1m"]  # 30天未到
    # 复盘: 现价 +2% → up 方向命中
    res = store.resolve_forecast(due_1w[0]["id"],
                                 realized_spot=fc["spot"] * 1.02)
    assert res["hit"] == 1
    assert res["realized_ret_pct"] == 2.0
    # 已复盘不再到期
    assert not [d for d in store.due_forecasts()
                if d["horizon"] == "1w"]


def test_resolve_down_hit_and_neutral_band():
    fc = _fc(direction="down", ret=-1.5)
    back = (datetime.now() - timedelta(days=40)).isoformat(
        timespec="seconds")
    store.save_forecast(fc, created_at=back)
    due = store.due_forecasts()
    assert len(due) == 2  # 1w/1m 都到期
    r1 = store.resolve_forecast(due[0]["id"], fc["spot"] * 0.98)  # down 命中
    assert r1["hit"] == 1
    # neutral 方向 ±1% 内算命中
    r2 = store.resolve_forecast(due[1]["id"], fc["spot"] * 1.005)
    assert r2["hit"] == 1
    r3 = store.resolve_forecast(due[1]["id"], fc["spot"] * 1.05)  # 重写为失手
    assert r3["hit"] == 0


def test_hit_stats():
    back = (datetime.now() - timedelta(days=40)).isoformat(
        timespec="seconds")
    store.save_forecast(_fc(), created_at=back)
    due = store.due_forecasts()
    for d in due:
        store.resolve_forecast(d["id"], 2700.0 * (1.01 if d["direction"] == "up" else 0.99))
    stats = store.hit_stats()
    assert stats["n"] == 2 and stats["hits"] >= 1
    assert 0 <= stats["hit_rate"] <= 1
    assert "1w" in stats["by_horizon"] and "1m" in stats["by_horizon"]
    stats_gc = store.hit_stats(iid="GC")
    assert stats_gc["n"] == 2
    assert store.hit_stats(iid="XAU")["n"] == 0
    assert store.hit_stats(iid="XAU")["hit_rate"] is None


def test_resolve_missing_row():
    assert store.resolve_forecast(99999, 100.0) is None


def test_db_path_env_isolation(tmp_path):
    # autouse fixture 已把 DB 指到 tmp；这里验证文件真实落盘
    store.save_forecast(_fc())
    from gold_advisor.config import resolve_db_path
    assert resolve_db_path().exists()
