#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 标的注册表测试。"""
import pytest

from gold_advisor import instruments as inst


def test_registry_main_instruments_complete():
    mains = inst.list_instruments()
    ids = {i["id"] for i in mains}
    # 金价类 5 + ETF 4 + 黄金股类 3 = 12 个主标的
    assert {"XAU", "GC", "SHFE_AU", "SGE_AU9999", "PAPER_GOLD",
            "ETF_518880", "ETF_159937", "ETF_159934", "GLD",
            "GOLD_STOCK_INDEX", "GOLD_STOCK_ETF", "GDX"} <= ids
    for i in mains:
        assert i["id"] and i["name"] and i["category"] and i["currency"]


def test_supporting_excluded_by_default():
    ids = {i["id"] for i in inst.list_instruments()}
    assert "DXY" not in ids and "VIX" not in ids
    ids_all = {i["id"] for i in inst.list_instruments(
        include_supporting=True)}
    assert {"DXY", "VIX", "SPX", "SILVER", "WTI", "USDCNY"} <= ids_all


def test_category_filter():
    etfs = inst.list_instruments(category="etf")
    assert {i["id"] for i in etfs} == {"ETF_518880", "ETF_159937",
                                       "ETF_159934", "GLD"}


def test_get_instrument_unknown_raises_with_hint():
    with pytest.raises(KeyError) as e:
        inst.get_instrument("NOPE")
    assert "可用标的" in str(e.value)


def test_paper_gold_is_proxy():
    pg = inst.get_instrument("PAPER_GOLD")
    assert pg["proxy"] is True
    assert "XAU" in pg["proxy_of"]
    assert "代理" in pg["proxy_note"]


def test_gc_backend_chain_order():
    gc = inst.get_instrument("GC")
    kinds = [b["kind"] for b in gc["backends"]]
    assert kinds[0] == "em" and kinds[1] == "yf"


def test_register_extra():
    n = inst.register_extra([
        {"id": "etf_518800", "name": "国泰黄金ETF", "category": "etf",
         "currency": "CNY",
         "backends": [{"kind": "em", "symbol": "1.518800"}]},
        # 重复 id 跳过
        {"id": "XAU", "name": "覆盖不应生效"},
        # 缺 backends 也可注册
        {"id": "MY_FUND", "name": "自定义"},
        # 缺 id 忽略
        {"name": "bad"},
    ])
    assert n == 2
    got = inst.get_instrument("ETF_518800")
    assert got["backends"][0]["symbol"] == "1.518800"
    assert inst.get_instrument("XAU")["name"] == "伦敦金现货"
    assert inst.get_instrument("MY_FUND")["category"] == "etf"


def test_registered_extra_persists_in_list():
    inst.register_extra([{"id": "ZZZ", "name": "测试", "category": "etf"}])
    assert any(i["id"] == "ZZZ" for i in inst.list_instruments())
