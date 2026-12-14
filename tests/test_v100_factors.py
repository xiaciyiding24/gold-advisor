#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 因子引擎测试。"""
import datetime as dt

from gold_advisor import factors_engine  as fx
from gold_advisor import factors_base as base
from gold_advisor import factors_central_bank as central_bank
from gold_advisor import factors_correlated as correlated
from gold_advisor import factors_engine as engine
from gold_advisor import factors_fund_flow as fund_flow
from gold_advisor import factors_geopolitics as geopolitics
from gold_advisor import factors_policy_event as policy_event
from gold_advisor import factors_real_rate as real_rate
from gold_advisor import factors_technical as technical
from gold_advisor import factors_usd_dollar as usd_dollar


# ── 合成数据构造器 ──

def _klines(closes, start="2026-01-01"):
    rows = []
    d = dt.date(2026, 1, 1)
    for i, c in enumerate(closes):
        while d.weekday() >= 5:
            d = dt.date.fromordinal(d.toordinal() + 1)
        rows.append({"date": d.isoformat(), "open": c, "high": c * 1.01,
                     "low": c * 0.99, "close": c, "vol": 1000})
        d = dt.date.fromordinal(d.toordinal() + 1)
    return rows


def _flat(n=90, v=100.0):
    return [v] * n


def _rising(n=90, base=100.0, step=0.25, last_n=21):
    vals = [base] * n
    for i in range(1, last_n):
        vals[n - last_n + i] = base + i * step
    vals[-1] = base + (last_n - 1) * step
    return vals


def _falling(n=90, base=200.0, step=1.0):
    return [base - i * step for i in range(n)]


# ── base 工具 ──

def test_clamp_and_lin_map():
    assert base.clamp(150) == 100
    assert base.clamp(-150) == -100
    assert base.clamp(5, -10, 10) == 5
    assert base.lin_map(0.5, 0, 1, 0, 100) == 50
    assert base.lin_map(2, 0, 1, 0, 100) == 100  # 截断
    assert base.lin_map(1, 0, 1, 100, 0) == 0    # 反向区间


def test_pct_change_sma():
    assert abs(base.pct_change([100, 110], 1) - 0.10) < 1e-9
    assert base.pct_change([100], 1) is None
    assert base.sma([1, 2, 3], 2) == 2.5
    assert base.sma([1], 2) is None


def test_rsi():
    up = [float(i) for i in range(1, 30)]          # 单边涨
    assert base.rsi(up, 14) == 100.0
    down = [30.0 - i for i in range(1, 30)]        # 单边跌
    assert base.rsi(down, 14) == 0.0
    flat = [100.0] * 30
    assert base.rsi(flat, 14) == 50.0
    assert base.rsi([1, 2], 14) is None


def test_series_change():
    s = [{"value": 1.0}, {"value": 2.0}, {"value": 3.0}, {"value": 5.0}]
    assert base.series_change(s, 3) == 4.0
    assert base.series_change(s[:2], 3) is None


# ── 美元因子 ──

def test_usd_strong_is_bearish():
    r = usd_dollar.score(ctx={"dxy_rows": _klines(_rising(step=0.25))})
    assert r["data_ok"] and r["score"] < -30
    assert "DXY" in r["note"]


def test_usd_weak_is_bullish():
    r = usd_dollar.score(ctx={"dxy_rows": _klines(_falling(step=0.4))})
    assert r["data_ok"] and r["score"] > 20


def test_usd_missing_data():
    r = usd_dollar.score(ctx={"dxy_rows": []})
    assert not r["data_ok"] and r["confidence"] == 0.0


# ── 实际利率因子 ──

def test_real_rate_high_rising_bearish():
    series = [{"date": f"2026-0{i}", "value": v}
              for i, v in enumerate([3.0, 3.1, 3.2, 3.3, 3.4, 3.5], 1)]
    r = real_rate.score(ctx={"dfii10": series})
    assert r["data_ok"] and r["score"] < -40
    assert r["detail"]["tips_10y_pct"] == 3.5


def test_real_rate_falling_bullish():
    series = [{"date": f"2026-0{i}", "value": v}
              for i, v in enumerate([2.8, 2.5, 2.2, 1.6, 1.2, 0.8], 1)]
    r = real_rate.score(ctx={"dfii10": series})
    assert r["data_ok"] and r["score"] > 20


def test_real_rate_missing():
    assert not real_rate.score(ctx={"dfii10": []})["data_ok"]


# ── 地缘因子 ──

def test_geopolitics_elevated_bullish():
    vals = [100.0 + i * 10 for i in range(12)]     # 100→210
    rows = [{"month": f"2025-{m + 1:02d}", "gpr": v}
            for m, v in enumerate(vals)]
    r = geopolitics.score(ctx={"gpr": rows})
    assert r["data_ok"] and 15 < r["score"] <= 100


def test_geopolitics_calm_slightly_bearish():
    vals = [200.0 - i * 10 for i in range(12)]     # 200→90
    rows = [{"month": f"2025-{m + 1:02d}", "gpr": v}
            for m, v in enumerate(vals)]
    r = geopolitics.score(ctx={"gpr": rows})
    assert r["data_ok"] and r["score"] < 0


def test_geopolitics_events_only():
    r = geopolitics.score(ctx={"gpr": [],
                               "events": [{"event": "冲突升级",
                                           "impact": 70}]})
    assert r["data_ok"] and r["score"] == 70
    assert r["confidence"] == 0.4  # 仅定性，低置信


def test_geopolitics_events_blend():
    rows = [{"month": f"2025-{m + 1:02d}", "gpr": 100.0}
            for m in range(12)]
    r = geopolitics.score(ctx={"gpr": rows,
                               "events": [{"event": "x", "impact": 100}]})
    # 量化 30（水平加成封顶）×0.7 + 100×0.3
    assert 30 <= r["score"] <= 60


def test_geopolitics_all_missing():
    r = geopolitics.score(ctx={"gpr": [], "events": []})
    assert not r["data_ok"]


# ── 资金流向因子 ──

def test_fund_flow_inflow_and_domestic_premium():
    holdings = [{"date": f"2026-08-{i:02d}", "tonnes": 900 + i * 1.5}
                for i in range(1, 22)]
    ctx = {"spdr": holdings,
           "au_rows": _klines(_rising(n=60, base=600, step=0.4, last_n=21)),
           "gc_rows": _klines(_rising(n=60, base=2600, step=0.2, last_n=21))}
    r = fund_flow.score(ctx=ctx)
    assert r["data_ok"] and r["score"] > 30
    assert "SPDR" in r["note"]


def test_fund_flow_outflow_bearish():
    holdings = [{"date": f"2026-08-{i:02d}", "tonnes": 950 - i * 1.5}
                for i in range(1, 22)]
    ctx = {"spdr": holdings,
           "au_rows": _klines(_flat(60, 600.0)),
           "gc_rows": _klines(_flat(60, 2600.0))}
    r = fund_flow.score(ctx=ctx)
    assert r["data_ok"] and r["score"] < -20
    assert r["confidence"] == 0.8  # 价差分量得 0 分但参与加权


def test_fund_flow_all_missing():
    ctx = {"spdr": [], "au_rows": [], "gc_rows": []}
    assert not fund_flow.score(ctx=ctx)["data_ok"]


# ── 央行购金因子 ──

def test_central_bank_strong_buying():
    purchases = [{"year": y, "tonnes": t} for y, t in
                 [(2019, 400), (2020, 450), (2021, 500), (2022, 550),
                  (2023, 600), (2024, 1082)]]
    r = central_bank.score(ctx={"cb_purchases": purchases})
    assert r["data_ok"] and r["score"] > 30
    assert r["detail"]["latest_year"] == 2024


def test_central_bank_weak():
    purchases = [{"year": y, "tonnes": t} for y, t in
                 [(2019, 600), (2020, 500), (2021, 400), (2022, 300),
                  (2023, 250), (2024, 150)]]
    r = central_bank.score(ctx={"cb_purchases": purchases})
    assert r["data_ok"] and r["score"] < -10


def test_central_bank_bundled_csv_available():
    rows = central_bank.load_purchases()
    assert len(rows) >= 15
    assert rows[-1]["tonnes"] >= 800  # 2022-2024 千吨级购金周期


def test_central_bank_missing():
    assert not central_bank.score(
        ctx={"cb_purchases": [{"year": 1, "tonnes": 1.0}] * 3})["data_ok"]


# ── 政策事件因子 ──

def test_policy_rate_cut_cycle_bullish():
    series = [{"value": v} for v in [5.4, 5.3, 5.1, 4.9, 4.6, 4.3]]
    r = policy_event.score(ctx={"dff": series})
    assert r["data_ok"] and r["score"] >= 40


def test_policy_with_negative_event():
    series = [{"value": v} for v in [5.4, 5.3, 5.1, 4.9, 4.6, 4.3]]
    r = policy_event.score(ctx={"dff": series,
                                "policy_events": [{"event": "关税",
                                                   "impact": -40}]})
    assert r["data_ok"] and -10 < r["score"] < 20


def test_policy_events_only():
    r = policy_event.score(ctx={"dff": [],
                                "policy_events": [{"impact": 60}]})
    assert r["data_ok"] and r["score"] == 60


def test_policy_all_missing():
    assert not policy_event.score(ctx={})["data_ok"]


# ── 技术面因子 ──

def test_technical_uptrend():
    closes = [200.0 + i * 0.5 for i in range(120)]
    r = technical.score(ctx={"klines": _klines(closes)})
    assert r["data_ok"] and r["score"] > 50
    assert "多头" in r["note"]


def test_technical_downtrend():
    closes = [400.0 - i * 1.0 for i in range(120)]
    r = technical.score(ctx={"klines": _klines(closes)})
    assert r["data_ok"] and r["score"] < -30
    assert "空头" in r["note"]


def test_technical_insufficient():
    assert not technical.score(ctx={"klines": _klines([1.0] * 5)})["data_ok"]


def test_technical_score_bounded():
    closes = [200.0 + i * 0.5 for i in range(120)]
    r = technical.score(ctx={"klines": _klines(closes)})
    assert -100 <= r["score"] <= 100


# ── 关联资产因子 ──

def test_correlated_risk_off_bullish():
    ctx = {
        "vix_rows": _klines([30.0] * 30),
        "spx_rows": _klines(_falling(n=60, base=6000, step=8.0)),
        "gc_rows": _klines(_rising(n=60, base=2600, step=1.0, last_n=21)),
        "silver_rows": _klines(_flat(60, 31.0)),
        "wti_rows": _klines(_rising(n=60, base=70, step=0.25, last_n=21)),
    }
    r = correlated.score(ctx=ctx)
    assert r["data_ok"] and 5 < r["score"] < 40
    assert r["detail"]["vix"] == 30.0


def test_correlated_all_missing():
    ctx = {"vix_rows": [], "spx_rows": [], "silver_rows": [],
           "wti_rows": [], "gc_rows": []}
    assert not correlated.score(ctx=ctx)["data_ok"]


# ── 引擎汇总 ──

def test_engine_full_ctx():
    ctx = {
        "klines": _klines(_rising(n=120, base=2600, step=0.5, last_n=21)),
        "dxy_rows": _klines(_flat(90)),
        "dfii10": [{"value": 1.5}] * 6,
        "gpr": [{"month": f"2025-{m + 1:02d}", "gpr": 100.0}
                for m in range(12)],
        "spdr": [{"date": f"2026-08-{i:02d}", "tonnes": 900.0}
                 for i in range(1, 22)],
        "au_rows": _klines(_flat(60, 600.0)),
        "gc_rows": _klines(_flat(60, 2600.0)),
        "cb_purchases": [{"year": y, "tonnes": t} for y, t in
                         [(2018, 656), (2019, 605), (2020, 255),
                          (2021, 450), (2022, 1082), (2023, 1037),
                          (2024, 1045)]],
        "dff": [{"value": 5.3}] * 6,
    }
    out = engine.score_all("GC", ctx=ctx)
    assert len(out["factors"]) == 8
    assert abs(sum(out["weights"].values()) - 1.0) < 0.01
    assert out["factors_ok"] == 8
    assert 0 < out["data_coverage"] <= 1
    assert -100 <= out["total"] <= 100
    assert out["signal"] in ("看多", "中性", "看空")
    for f in out["factors"]:
        assert f["weight"] is not None and f["factor"]


def test_engine_weights_override():
    ctx = {"klines": _klines(_flat(60, 100.0))}
    w = {"technical": 1.0}
    out = engine.score_all("GC", weights=w, ctx=ctx)
    assert out["weights"]["technical"] == 1.0
    # 只有 technical 有权重 → total == technical 分量
    tech = next(f for f in out["factors"] if f["factor"] == "technical")
    assert out["total"] == tech["score"] or tech["confidence"] == 0.0


def test_engine_offline_integration():
    """离线（sample）环境下引擎应可用，至少一半因子有数据。"""
    out = engine.score_all("GC")
    assert len(out["factors"]) == 8
    assert out["factors_ok"] >= 4
    assert out["signal"] in ("看多", "中性", "看空")


def test_engine_fast_fail_no_network(monkeypatch):
    """无 ctx 且外部数据失败 → 因子自动剔除而非崩溃。"""
    def boom(*a, **kw):
        raise IOError("offline")
    for m in ("gold_advisor.data_fred", "gold_advisor.data_spdr",
              "gold_advisor.data_gpr"):
        monkeypatch.setattr(f"{m}.http_get_text", boom)
    out = engine.score_all("GC")
    assert len(out["factors"]) == 8
    assert out["data_coverage"] < 1.0


def test_package_exports():
    assert callable(fx.score_all) and callable(fx.describe_weights)
