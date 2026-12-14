#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 数据层测试：缓存/东财/yf/ak/fred/spdr/gpr/sample/统一入口。"""
import os
import time
import types

import pandas as pd
import pytest

import gold_advisor.data_cache as cache
import gold_advisor.data_prices as prices
from gold_advisor import data_ak_client as ak_client
from gold_advisor import data_em_push2 as em_push2
from gold_advisor import data_sample_loader as sample_loader
from gold_advisor.data_em_push2 import EastMoneyClient
from gold_advisor.data_fred import fetch_fred_series
from gold_advisor.data_gpr import fetch_gpr
from gold_advisor.data_sample_loader import load_hist_sample
from gold_advisor.data_spdr import fetch_gld_holdings
from gold_advisor.data_yf_client import _days_to_period, fetch_yf_history, fetch_yf_quote


# ── 缓存 ──

def test_cache_roundtrip():
    assert cache.cache_get("k1") is None
    assert cache.cache_set("k1", {"a": 1}) is True
    assert cache.cache_get("k1") == {"a": 1}


def test_cache_ttl_expiry(monkeypatch, tmp_path):
    monkeypatch.setenv("GOLD_ADVISOR_CACHE_TTL", "60")
    cache.cache_set("k2", [1, 2])
    p = cache._cache_dir() / "k2.json"
    old = time.time() - 3600
    os.utime(p, (old, old))
    assert cache.cache_get("k2") is None
    # ttl=-1 强制读陈旧
    assert cache.cache_get("k2", ttl=-1) == [1, 2]


def test_cache_disabled(monkeypatch):
    monkeypatch.setenv("GOLD_ADVISOR_CACHE_TTL", "0")
    assert cache.cache_set("k3", {"x": 1}) is False
    assert cache.cache_get("k3") is None


def test_cache_clear(monkeypatch):
    cache.cache_set("pre_a", 1)
    cache.cache_set("pre_b", 2)
    cache.cache_set("other", 3)
    assert cache.cache_clear("pre") == 2
    assert cache.cache_get("other") == 3
    assert cache.cache_clear() >= 1


# ── 东财 push2 ──

def _em_quote_payload(price=270050, chg=85, f59=2):
    return {"data": {"f43": price, "f44": 272000, "f45": 268000,
                     "f46": 269000, "f47": 123456, "f57": "GC00Y",
                     "f58": "COMEX黄金", "f59": f59, "f60": 269500,
                     "f170": chg}}


def test_em_quote_parse():
    c = EastMoneyClient(timeout=1)
    c._get_json = lambda url, retries=None: _em_quote_payload()
    q = c.get_quote("101.GC00Y")
    assert q["price"] == 2700.50  # f59=2 → 两位小数还原
    assert abs(q["chg_pct"] - 0.85) < 1e-9
    assert q["name"] == "COMEX黄金"


def test_em_quote_empty_returns_empty():
    c = EastMoneyClient(timeout=1)
    c._get_json = lambda url, retries=None: {"data": None}
    assert c.get_quote("101.GC00Y") == {}


def test_em_klines_parse_and_badline():
    c = EastMoneyClient(timeout=1)
    payload = {"data": {"klines": [
        "2026-08-28,2650.0,2700.1,2712.0,2640.5,123456",
        "bad-line",
        "2026-08-29,2700.0,2710.2,2720.0,2695.0,654321",
    ]}}
    c._get_json = lambda url, retries=None: payload
    rows = c.get_klines("101.GC00Y", days=10)
    assert len(rows) == 2
    assert rows[0]["close"] == 2700.1 and rows[1]["vol"] == 654321


def test_em_host_rotation_and_throttle_state():
    c = EastMoneyClient(timeout=1)
    h1 = c._next_host()
    h2 = c._next_host()
    assert h1 != h2  # 双主机轮换
    assert EastMoneyClient._last_request_ts > 0 or True  # 节流时间戳字段存在


def test_em_get_json_error_returns_error_dict(monkeypatch):
    import urllib.request as urlreq
    c = EastMoneyClient(timeout=1)
    c._throttle = lambda: None  # 测试不等待节流
    monkeypatch.setattr(time, "sleep", lambda s: None)

    def boom(*a, **kw):
        raise IOError("net down")

    monkeypatch.setattr(urlreq, "urlopen", boom)
    out = c._get_json("https://example.com/x", retries=2)
    assert "_error" in out and "net down" in out["_error"]


# ── yfinance ──

def test_days_to_period_mapping():
    assert _days_to_period(5) == "5d"
    assert _days_to_period(30) == "1mo"
    assert _days_to_period(90) == "3mo"
    assert _days_to_period(180) == "6mo"
    assert _days_to_period(365) == "1y"
    assert _days_to_period(800) == "2y"
    assert _days_to_period(1300) == "5y"
    assert _days_to_period(2600) == "10y"
    assert _days_to_period(9000) == "max"


def _install_fake_yf(monkeypatch, df):
    fake = types.ModuleType("yfinance")

    class T:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, **kw):
            return df

    fake.Ticker = T
    monkeypatch.setitem(__import__("sys").modules, "yfinance", fake)


def test_yf_history_conversion(monkeypatch):
    idx = pd.to_datetime(["2026-08-28", "2026-08-31"])
    df = pd.DataFrame({"Open": [1.0, 2.0], "High": [1.5, 2.5],
                       "Low": [0.9, 1.9], "Close": [1.2, 2.2],
                       "Volume": [100, 200]}, index=idx)
    _install_fake_yf(monkeypatch, df)
    rows = fetch_yf_history("XAUUSD=X", days=5)
    assert len(rows) == 2
    assert rows[-1] == {"date": "2026-08-31", "open": 2.0, "high": 2.5,
                        "low": 1.9, "close": 2.2, "vol": 200}


def test_yf_history_filters_nonpositive_close(monkeypatch):
    idx = pd.to_datetime(["2026-08-28", "2026-08-31", "2026-09-01"])
    df = pd.DataFrame({"Open": [1.0, 2.0, 0.0], "High": [1.5, 2.5, 0.0],
                       "Low": [0.9, 1.9, 0.0], "Close": [1.2, 2.2, 0.0],
                       "Volume": [100, 200, 0]}, index=idx)
    _install_fake_yf(monkeypatch, df)
    rows = fetch_yf_history("XAUUSD=X", days=5)
    assert len(rows) == 2


def test_yf_history_empty_and_error(monkeypatch):
    _install_fake_yf(monkeypatch, pd.DataFrame())
    assert fetch_yf_history("XAUUSD=X", days=5) == []
    fake = types.ModuleType("yfinance")

    class T2:
        def __init__(self, s):
            pass

        def history(self, **kw):
            raise IOError("down")

    fake.Ticker = T2
    monkeypatch.setitem(__import__("sys").modules, "yfinance", fake)
    assert fetch_yf_history("XAUUSD=X", days=5) == []


def test_yf_quote(monkeypatch):
    idx = pd.to_datetime(["2026-08-28", "2026-08-31"])
    df = pd.DataFrame({"Open": [1.0, 2.0], "High": [1.5, 2.5],
                       "Low": [0.9, 1.9], "Close": [1.2, 2.2],
                       "Volume": [100, 200]}, index=idx)
    _install_fake_yf(monkeypatch, df)
    q = fetch_yf_quote("GLD")
    assert q["price"] == 2.2
    assert q["prev_close"] == 1.2
    # chg_pct 保留 6 位小数
    assert abs(q["chg_pct"] - (2.2 / 1.2 - 1)) < 1e-6
    assert q["name"] == "GLD"


# ── akshare ──

def _install_fake_ak(monkeypatch, **fns):
    fake = types.ModuleType("akshare")
    for k, fn in fns.items():
        setattr(fake, k, fn)
    monkeypatch.setitem(__import__("sys").modules, "akshare", fake)


def test_ak_sge_history(monkeypatch):
    df = pd.DataFrame({
        "date": ["2026-08-28", "2026-08-29"],
        "open": [601.0, 602.0], "high": [605.0, 606.0],
        "low": [600.0, 601.0], "close": [603.0, 605.5],
    })
    _install_fake_ak(monkeypatch, spot_hist_sge=lambda: df)
    rows = ak_client.fetch_sge_history(days=10)
    assert len(rows) == 2 and rows[-1]["close"] == 605.5


def test_ak_sge_failure_returns_empty(monkeypatch):
    def boom():
        raise RuntimeError("pandas3 incompatible")

    _install_fake_ak(monkeypatch, spot_hist_sge=boom)
    assert ak_client.fetch_sge_history(days=10) == []


def test_ak_etf_history_cn_columns(monkeypatch):
    df = pd.DataFrame({
        "日期": ["2026-08-28", "2026-08-29"],
        "开盘": [7.30, 7.35], "收盘": [7.40, 7.45],
        "最高": [7.45, 7.50], "最低": [7.28, 7.33],
        "成交量": [100000, 120000],
    })
    _install_fake_ak(monkeypatch,
                     fund_etf_hist_em=lambda **kw: df)
    rows = ak_client.fetch_etf_history_em("518880", days=30)
    assert rows[-1]["close"] == 7.45
    assert rows[0]["date"] == "2026-08-28"


def test_ak_etf_missing_module(monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "akshare", None)
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "akshare":
            raise ImportError("no akshare")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert ak_client.fetch_sge_history(days=10) == []


# ── FRED / SPDR / GPR ──

def test_fred_parse(monkeypatch):
    import gold_advisor.data_fred as fred_mod
    text = ("observation_date,DFII10\n"
            "2026-08-01,1.50\n2026-08-02,.\n2026-08-03,1.60\n")
    calls = {"n": 0}

    def fake_get(url, **kw):
        calls["n"] += 1
        return text

    monkeypatch.setattr(fred_mod, "http_get_text", fake_get)
    rows = fetch_fred_series("DFII10")
    assert len(rows) == 2 and rows[-1]["value"] == 1.6
    # 缓存命中：不再发请求
    fetch_fred_series("DFII10")
    assert calls["n"] == 1


def test_fred_legacy_header(monkeypatch):
    import gold_advisor.data_fred as fred_mod
    text = "DATE,DFII10\n2026-08-01,2.10\n"
    monkeypatch.setattr(fred_mod, "http_get_text",
                        lambda url, **kw: text)
    rows = fetch_fred_series("DFII10", use_cache=False)
    assert rows == [{"date": "2026-08-01", "value": 2.1}]


def test_fred_failure_returns_empty(monkeypatch):
    import gold_advisor.data_fred as fred_mod

    def boom(url, **kw):
        raise IOError("down")

    monkeypatch.setattr(fred_mod, "http_get_text", boom)
    assert fetch_fred_series("DFII10", use_cache=False) == []


def test_spdr_parse_mmddyyyy(monkeypatch):
    import gold_advisor.data_spdr as spdr_mod
    text = ('"Date","GLD Close","GLD NAV",'
            '"Total Net Asset Value in Millions",'
            '"Ounces of gold in trust","Tonnes of gold in trust"\n'
            '"01/05/2026","241.2",240.9,"74,500","29,000,000","901.8"\n'
            '"01/02/2026","239.8",239.5,"74,100","28,950,000","899.2"\n')
    monkeypatch.setattr(spdr_mod, "http_get_text", lambda url, **kw: text)
    rows = fetch_gld_holdings(use_cache=False)
    assert len(rows) == 2
    assert rows[0]["date"] == "2026-01-02"  # 升序
    assert rows[-1]["tonnes"] == 901.8


def test_spdr_failure_returns_empty(monkeypatch):
    import gold_advisor.data_spdr as spdr_mod

    def boom(url, **kw):
        raise IOError("down")

    monkeypatch.setattr(spdr_mod, "http_get_text", boom)
    assert fetch_gld_holdings(use_cache=False) == []


def test_gpr_parse(monkeypatch):
    import gold_advisor.data_gpr as gpr_mod
    text = ('month,GPR,GPRT,GPRC\n'
            '2026-07-01,120.5,9.1,11.2\n'
            '2026-08-01,135.0,10.0,12.5\n')
    monkeypatch.setattr(gpr_mod, "http_get_text", lambda url, **kw: text)
    rows = fetch_gpr(use_cache=False)
    assert rows[-1]["month"] == "2026-08"
    assert rows[-1]["gpr"] == 135.0


# ── sample 与统一入口 ──

def test_sample_loader():
    rows = load_hist_sample("XAU")
    assert len(rows) >= 200
    assert load_hist_sample("NOT_EXIST") == []
    assert sample_loader.load_sample("nope", default={}) == {}


def test_fetch_history_offline_uses_sample():
    r = prices.fetch_history("XAU", days=100)
    assert r["source"] == "sample"
    assert 0 < len(r["rows"]) <= 100
    assert r["currency"] == "USD"


def test_fetch_history_backend_chain(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    rows = [{"date": f"2026-08-{d:02d}", "open": 1, "close": 2,
             "high": 3, "low": 0.5, "vol": 9} for d in range(1, 29)]
    monkeypatch.setattr(em_push2, "fetch_em_klines",
                        lambda secid, days=250: rows)
    r = prices.fetch_history("GC", days=30)
    assert r["source"] == "em:101.GC00Y"
    assert r["as_of"] == "2026-08-28"
    # 已写入缓存（days=30 归一到 60 桶）
    assert cache.cache_get("hist_GC_60") is not None


def test_fetch_history_uses_fresh_cache(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    cache.cache_set("hist_XAU_400", {"instrument": "XAU", "rows": [
        {"date": "2026-09-01", "close": 1.0}], "source": "em:x",
        "as_of": "2026-09-01", "currency": "USD", "name": "伦敦金现货",
        "category": "spot", "proxy": False, "proxy_note": ""})
    # days=250 与 days=280 同属 400 桶 → 命中同一条缓存
    r = prices.fetch_history("XAU", days=250)
    assert r["source"] == "em:x"


def test_fetch_history_all_fail_falls_to_sample(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    monkeypatch.setattr(em_push2, "fetch_em_klines",
                        lambda secid, days=250: [])
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_history",
                        lambda s, days=250: [])
    r = prices.fetch_history("GC", days=30)
    assert r["source"] == "sample"
    assert r["backend_errors"]  # 记录了失败后端


def test_fetch_history_stale_cache(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE")
    cache.cache_set("hist_GC_60", {"instrument": "GC", "rows": [
        {"date": "2026-09-01", "close": 9.9}], "source": "em:101.GC00Y",
        "as_of": "2026-09-01", "currency": "USD", "name": "COMEX黄金期货",
        "category": "futures", "proxy": False, "proxy_note": ""})
    # 让陈旧可读但新鲜不可读：TTL 已过（mtime 造假）
    p = cache._cache_dir() / "hist_GC_60.json"
    old = time.time() - 7200
    os.utime(p, (old, old))
    monkeypatch.setattr(prices, "load_hist_sample", lambda iid: [])
    monkeypatch.setattr(em_push2, "fetch_em_klines",
                        lambda secid, days=250: [])
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_history",
                        lambda s, days=250: [])
    r = prices.fetch_history("GC", days=30)
    assert r["source"].startswith("stale(")
    assert r["rows"][-1]["close"] == 9.9


def test_paper_gold_proxy_synthetic():
    xau = load_hist_sample("XAU")
    fx = load_hist_sample("USDCNY")
    r = prices.fetch_history("PAPER_GOLD", days=260)
    assert r["proxy"] is True
    assert r["rows"], "纸黄金代理序列应有数据"
    expect_last = round(xau[-1]["close"] * fx[-1]["close"], 2)
    assert abs(r["rows"][-1]["close"] - expect_last) < 0.51
    assert r["proxy_note"]


def test_paper_gold_fx_missing_falls_back_sge(monkeypatch):
    real = sample_loader.load_hist_sample
    monkeypatch.setattr(prices, "load_hist_sample",
                        lambda iid: ([] if iid == "USDCNY"
                                     else real(iid)))
    r = prices.fetch_history("PAPER_GOLD", days=260)
    au = real("SGE_AU9999")
    assert r["rows"][-1]["close"] == au[-1]["close"]


def test_fetch_quote_offline_sample():
    q = prices.fetch_quote("XAU")
    rows = load_hist_sample("XAU")
    assert q["source"] == "sample"
    assert q["price"] == rows[-1]["close"]
    assert q["chg_pct"] == round(rows[-1]["close"] / rows[-2]["close"] - 1, 6)


def test_fetch_quote_no_sample_empty():
    r = prices.fetch_quote("DOES_NOT_EXIST", allow_sample=True)
    assert r == {}


def test_fetch_batch_isolation():
    out = prices.fetch_batch(["XAU", "NOPE"])
    assert out["XAU"]["rows"]
    assert out["NOPE"]["source"] == "error"
