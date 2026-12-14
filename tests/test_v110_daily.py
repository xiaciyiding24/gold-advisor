#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.1.0 每日数据/跟进分析测试：price_store + followup + daily/followup CLI。"""
import datetime as dt
import json
from datetime import timedelta

import gold_cli
from gold_advisor import data_price_store as price_store
from gold_advisor import kb_forecast_store as forecast_store
from gold_advisor import kb_followup as followup


def _rows(dates, base=2600.0, step=2.0):
    return [{"date": d, "open": base + i * step,
             "high": base + i * step + 5, "low": base + i * step - 5,
             "close": base + i * step, "vol": 1000}
            for i, d in enumerate(dates)]


def _dates(n, start="2026-01-01"):
    d0 = dt.date.fromisoformat(start)
    out = []
    for i in range(n):
        d = dt.date.fromordinal(d0.toordinal() + i)
        out.append(d.isoformat())
    return out


# ── price_store ──

def test_upsert_and_get_roundtrip():
    rows = _rows(_dates(10))
    n = price_store.upsert_rows("GC", rows, source="t")
    assert n == 10
    got = price_store.get_history("GC")
    assert len(got) == 10
    assert got[0]["date"] == "2026-01-01"
    assert abs(got[-1]["close"] - (2600 + 9 * 2.0)) < 1e-9


def test_upsert_idempotent_and_replace():
    rows = _rows(_dates(10))
    price_store.upsert_rows("GC", rows)
    # 同日期新值 → REPLACE 而非新增
    fixed = [dict(rows[-1], close=9999.0)]
    price_store.upsert_rows("GC", fixed)
    got = price_store.get_history("GC")
    assert len(got) == 10 and got[-1]["close"] == 9999.0


def test_upsert_skips_bad_rows():
    rows = _rows(_dates(3)) + [{"date": "", "close": 1.0},
                               {"date": "2026-02-01", "close": 0}]
    assert price_store.upsert_rows("XAU", rows) == 3


def test_get_history_limit_returns_oldest_n():
    price_store.upsert_rows("GC", _rows(_dates(20)))
    got = price_store.get_history("GC", limit=5)
    assert [r["date"] for r in got] == _dates(20)[-5:]


def test_last_date_and_coverage():
    price_store.upsert_rows("GC", _rows(_dates(5)))
    price_store.upsert_rows("XAU", _rows(_dates(7), base=2000.0))
    assert price_store.last_date("GC") == _dates(5)[-1]
    assert price_store.last_date("NOPE") is None
    cov = {c["iid"]: c for c in price_store.coverage()}
    assert cov["GC"]["n"] == 5 and cov["XAU"]["n"] == 7
    assert cov["GC"]["first"] == "2026-01-01"


def test_merge_with_live_dedupe_and_grow():
    # 本地库先有 10 天
    price_store.upsert_rows("GC", _rows(_dates(10)))
    # live 数据：重叠 5 天（值更新）+ 新 3 天
    live = _rows(_dates(13), base=2700.0, step=1.0)
    m = price_store.merge_with_live("GC", live_rows=live, days=13)
    assert m["total"] == 13 and m["new"] == 3
    assert m["last"] == _dates(13)[-1]
    # 重叠日期 live 优先
    got = price_store.get_history("GC")
    assert got[9]["close"] == 2700.0 + 9 * 1.0  # 第10天被 live 覆盖


def test_merge_with_live_empty_store():
    m = price_store.merge_with_live("XAU", live_rows=_rows(_dates(4)))
    assert m["total"] == 4 and m["new"] == 4


def test_merge_with_live_offline_fetch_fallback():
    """live_rows=None 时自动拉取（离线→sample），不抛异常。"""
    m = price_store.merge_with_live("GC", days=50)
    assert m["total"] > 0


def test_fetch_history_bucket_cache_sharing(monkeypatch):
    """v1.1.0 性能优化：不同 days 同桶共享缓存，只出网一次。"""
    from gold_advisor import data_prices as prices
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    calls = {"n": 0}

    def fake_fetch(secid, days=250):
        calls["n"] += 1
        return [{"date": f"2026-08-{d:02d}", "open": 1, "close": 2,
                 "high": 3, "low": 0.5, "vol": 9} for d in range(1, 29)]

    import gold_advisor.data_em_push2 as em_mod
    monkeypatch.setattr(em_mod, "fetch_em_klines", fake_fetch)
    r1 = prices.fetch_history("GC", days=280)   # → 400 桶
    r2 = prices.fetch_history("GC", days=250)   # → 400 桶，命中缓存
    r3 = prices.fetch_history("GC", days=30)    # → 60 桶，重新拉
    assert r1["source"] == r2["source"] == "em:101.GC00Y"
    assert calls["n"] == 2  # 只有两次真实出网
    # 尾部截断语义保留：days=30 只返回 28 行（mock 全量 28）
    assert len(r3["rows"]) <= 30


def _gc_kline_cache(last=2786.9, prev=2780.0):
    from gold_advisor import data_prices as prices
    rows = [{"date": f"2026-08-{d:02d}", "open": prev, "high": prev * 1.01,
             "low": prev * 0.99, "close": prev if d < 28 else last,
             "vol": 100} for d in range(1, 29)]
    prices.cache_set("hist_GC_60", {
        "instrument": "GC", "name": "COMEX黄金期货", "currency": "USD",
        "category": "futures", "proxy": False, "proxy_note": "",
        "rows": rows, "source": "em:101.GC00Y",
        "as_of": rows[-1]["date"]})


def test_fetch_quote_consistency_gate_rejects_outlier(monkeypatch):
    """实时价与K线背离 >10% → 以K线收盘为准并标记（东财口径背离守门）。"""
    from gold_advisor import data_prices as prices
    import gold_advisor.data_em_push2 as em_mod
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    _gc_kline_cache(last=2786.9)
    monkeypatch.setattr(em_mod, "fetch_em_quote",
                        lambda secid: {"name": "COMEX黄金", "code": "GC00Y",
                                       "price": 4370.4, "prev_close": 4396.4,
                                       "open": 4377.2, "high": 4382.0,
                                       "low": 4329.2, "vol": 52910.0,
                                       "chg_pct": -0.59})
    q = prices.fetch_quote("GC")
    assert q["price"] == 2786.9            # 以K线为准
    assert "quote_rejected" in q["source"]
    assert "dev=+5" in q["source"] or "dev=" in q["source"]


def test_fetch_quote_consistency_gate_passes_normal(monkeypatch):
    """偏离 ≤10% 的正常实时价直接放行。"""
    from gold_advisor import data_prices as prices
    import gold_advisor.data_em_push2 as em_mod
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    _gc_kline_cache(last=2786.9)
    monkeypatch.setattr(em_mod, "fetch_em_quote",
                        lambda secid: {"name": "COMEX黄金", "code": "GC00Y",
                                       "price": 2850.0, "prev_close": 2786.9,
                                       "open": 2790.0, "high": 2860.0,
                                       "low": 2780.0, "vol": 100.0,
                                       "chg_pct": 2.27})
    q = prices.fetch_quote("GC")
    assert q["price"] == 2850.0
    assert "quote_rejected" not in q["source"]
    assert "suspicious" not in q["source"]


def test_fetch_quote_suspicious_band_marked(monkeypatch):
    """偏离 10~25% → 放行但标 suspicious（供上层提示未验证）。"""
    from gold_advisor import data_prices as prices
    import gold_advisor.data_em_push2 as em_mod
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    _gc_kline_cache(last=2786.9)
    monkeypatch.setattr(em_mod, "fetch_em_quote",
                        lambda secid: {"name": "COMEX黄金", "code": "GC00Y",
                                       "price": 3200.0, "prev_close": 2786.9,
                                       "open": 2800.0, "high": 3210.0,
                                       "low": 2790.0, "vol": 100.0,
                                       "chg_pct": 14.8})
    q = prices.fetch_quote("GC")
    assert q["price"] == 3200.0
    assert "suspicious" in q["source"]
    assert "quote_rejected" not in q["source"]


def test_fetch_quote_no_anchor_marks_unverified(monkeypatch):
    """锚点不可得（K线/sample 全无）→ 放行但标 unverified。"""
    from gold_advisor import data_prices as prices
    import gold_advisor.data_em_push2 as em_mod
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    monkeypatch.setattr(em_mod, "fetch_em_klines",
                        lambda secid, days=250: [])
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_history",
                        lambda s, days=250: [])
    monkeypatch.setattr(prices, "load_hist_sample", lambda iid: [])
    monkeypatch.setattr(em_mod, "fetch_em_quote",
                        lambda secid: {"name": "COMEX黄金", "code": "GC00Y",
                                       "price": 4370.0, "prev_close": 4396.0,
                                       "open": 4377.0, "high": 4382.0,
                                       "low": 4329.0, "vol": 100.0,
                                       "chg_pct": -0.59})
    q = prices.fetch_quote("GC")
    assert q["price"] == 4370.0
    assert "unverified" in q["source"]


# ── followup ──

def _seed_forecasts(iid="GC", spot=2700.0, days_ago=40):
    """播种已到期预测（1w/1m 都到期）。返回创建条数。"""
    fc = {"iid": iid, "name": "t", "currency": "USD", "as_of": "2026-08-01",
          "spot": spot, "factor_total": 10.0, "confidence": "中",
          "generated_at": (dt.datetime.now()
                           - timedelta(days=days_ago)).isoformat(
              timespec="seconds"),
          "horizons": {
              "1w": {"direction": "up", "prob_up": 0.62,
                     "expected_ret_pct": 1.0, "p10_pct": -1.0,
                     "p50_pct": 1.0, "p90_pct": 3.0, "zh": "未来1周",
                     "trading_days": 5, "vol_pct": 1.0,
                     "target_range": [2673.0, 2781.0], "model_ests": {},
                     "weights": {}},
              "1m": {"direction": "down", "prob_up": 0.38,
                     "expected_ret_pct": -1.0, "p10_pct": -3.0,
                     "p50_pct": -1.0, "p90_pct": 1.0, "zh": "未来1个月",
                     "trading_days": 21, "vol_pct": 3.0,
                     "target_range": [2619.0, 2727.0], "model_ests": {},
                     "weights": {}}}}
    forecast_store.save_forecast(fc)
    return 2


def test_auto_resolve_with_price_fn():
    _seed_forecasts("GC", spot=2700.0)
    calls = []

    def px(iid):
        calls.append(iid)
        return 2754.0  # +2% → up 命中 / down 失手

    res = followup.auto_resolve(price_fn=px, iids=["GC"])
    assert len(res) == 2
    assert calls == ["GC"]  # 每标的只拉一次
    by_h = {r["horizon"]: r for r in res}
    assert by_h["1w"]["hit"] == 1
    assert by_h["1m"]["hit"] == 0
    assert by_h["1w"]["realized_ret_pct"] == 2.0
    # 复盘后无待办
    assert not followup.auto_resolve(price_fn=px, iids=["GC"])


def test_auto_resolve_price_none_skips():
    _seed_forecasts("XAU", spot=2000.0)
    res = followup.auto_resolve(price_fn=lambda iid: None, iids=["XAU"])
    assert res == []
    # 未被错误复盘
    assert forecast_store.due_forecasts(iid="XAU")


def test_auto_resolve_iids_filter():
    _seed_forecasts("GC")
    _seed_forecasts("XAU", spot=2000.0)
    res = followup.auto_resolve(price_fn=lambda iid: 100.0, iids=["GC"])
    assert all(r["iid"] == "GC" for r in res) and len(res) == 2


def test_calibration_buckets():
    # 播种 4 条不同概率的已到期预测
    for prob, spot, realized_px in ((0.70, 100.0, 110.0),   # 概率高,涨
                                    (0.60, 100.0, 105.0),   # 概率中,涨
                                    (0.42, 100.0, 98.0),    # 概率低,跌
                                    (0.30, 100.0, 97.0)):   # 概率低,跌
        back = (dt.datetime.now() - timedelta(days=40)).isoformat(
            timespec="seconds")
        fc = {"iid": "GC", "as_of": "2026-08-01", "spot": spot,
              "generated_at": back, "currency": "USD",
              "horizons": {"1w": {"direction": "up", "prob_up": prob,
                                  "expected_ret_pct": 1.0}}}
        fid = forecast_store.save_forecast(fc)
        row = forecast_store.due_forecasts()[0]
        forecast_store.resolve_forecast(row["id"], realized_px)
    cal = followup.calibration()
    assert cal["n"] >= 4
    b = {x["bucket"]: x for x in cal["buckets"]}
    assert b["≥65%"]["n"] >= 1 and b["≥65%"]["realized_up_rate"] == 1.0
    assert b["<45%"]["n"] >= 2 and b["<45%"]["realized_up_rate"] == 0.0


def test_calibration_empty():
    cal = followup.calibration()
    assert cal["n"] == 0
    assert all(x["n"] == 0 for x in cal["buckets"])


def test_followup_summary_structure():
    _seed_forecasts("GC")
    s = followup.followup_summary(iids=["GC"],
                                  price_fn=lambda iid: 2754.0)
    assert s["resolved"] and s["overall"]["n"] >= 2
    assert "GC" in s["by_iid"]
    assert s["calibration"]["n"] >= 2
    assert s["pending"] == 0


def test_summary_markdown_renders():
    _seed_forecasts("GC")
    s = followup.followup_summary(iids=["GC"],
                                  price_fn=lambda iid: 2754.0)
    md = followup.summary_markdown(s)
    assert "跟进分析" in md and "命中率" in md
    assert "概率校准" in md and "不代表未来" in md


def test_tracked_iids():
    _seed_forecasts("GC")
    followup.auto_resolve(price_fn=lambda iid: 2754.0, iids=["GC"])
    assert "GC" in forecast_store.tracked_iids()


# ── CLI ──

def test_cli_daily_status(capsys):
    price_store.upsert_rows("GC", _rows(_dates(5)))
    gold_cli.main(["daily", "--status"])
    out = capsys.readouterr().out
    assert "价格库覆盖" in out and "GC" in out
    assert "到期待复盘" in out


def test_cli_daily_offline_run(capsys, tmp_path):
    gold_cli.main(["daily", "--instruments", "GC,XAU", "--days", "60",
                   "--mc-paths", "100"])
    out = capsys.readouterr().out
    assert "每日数据获取" in out and "GC" in out
    assert "跟进复盘" in out and "当日分析" in out
    # 价格库确实累积
    assert price_store.last_date("GC")
    assert price_store.last_date("XAU")


def test_cli_daily_no_analyze_and_unknown(capsys):
    gold_cli.main(["daily", "--instruments", "NOTREAL", "--no-analyze"])
    out = capsys.readouterr().out
    assert "可用标的" in out  # 未知标的友好提示，不崩溃


def test_cli_daily_markdown(capsys):
    gold_cli.main(["daily", "--instruments", "GC", "--days", "60",
                   "--no-analyze", "--markdown"])
    out = capsys.readouterr().out
    assert "跟进分析已写出" in out


def test_cli_followup(capsys):
    _seed_forecasts("GC")
    gold_cli.main(["followup", "--instruments", "GC"])
    out = capsys.readouterr().out
    assert "自动复盘" in out
    assert "总命中率" in out or "暂无" in out


def test_cli_followup_no_auto(capsys):
    gold_cli.main(["followup", "--no-auto"])
    out = capsys.readouterr().out
    assert "自动复盘" not in out


def test_cli_followup_markdown(capsys):
    gold_cli.main(["followup", "--no-auto", "--markdown"])
    out = capsys.readouterr().out
    assert "跟进分析已写出" in out
