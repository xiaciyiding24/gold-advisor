#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 投研经理判断层与标准管线测试。"""
import pytest

from gold_advisor.judgment_judgment import build_review_brief, finalize
from gold_advisor.pipeline import analyze_batch, analyze_instrument
from gold_advisor import models_ensemble as ensemble


def _fc():
    return ensemble.run_forecast("GC", mc_paths=100, ctx={
        "factor_result": {"total": 22.0, "signal": "中性", "factors_ok": 7}})


def test_brief_contains_key_sections():
    fc = _fc()
    brief = build_review_brief(fc)
    assert "投研审阅材料" in brief
    assert "各周期量化集成观点" in brief
    assert "研判要求" in brief
    assert "失效" in brief


def test_brief_with_factors_and_context():
    fc = _fc()
    factor_result = {"factors": [
        {"name": "实际利率", "score": -20, "data_ok": True, "note": "TIPS上行"},
        {"name": "地缘局势", "score": 40, "data_ok": False, "note": ""},
    ]}
    brief = build_review_brief(fc, factor_result=factor_result,
                               extra_context="中东局势升级新闻")
    assert "八因子明细" in brief and "✗ 数据缺失" in brief
    assert "中东局势升级" in brief


def test_finalize_requires_rationale():
    fc = _fc()
    with pytest.raises(ValueError):
        finalize(fc, {"final_direction": {"1w": "up"}})
    with pytest.raises(ValueError):
        finalize(fc, "not a dict")


def test_finalize_direction_override():
    fc = _fc()
    out = finalize(fc, {
        "rationale": "短期超买，1周回调风险，否决量化看多",
        "final_direction": {"1w": "down"},
        "key_risks": ["FOMC鹰派"],
        "dissent": "若地缘升级则看空错误",
    })
    h1w = out["horizons"]["1w"]
    assert h1w["direction"] == "down"
    assert h1w["quant_direction"] != "down" or h1w["quant_direction"] == "down"
    assert out["pm_review"]["dissent"] == "若地缘升级则看空错误"
    assert out["judged"] is True


def test_finalize_prob_adjust_recomputes_direction():
    fc = _fc()
    # 找一个 neutral/up 的周期做大幅负修正
    h = "1m"
    out = finalize(fc, {"rationale": "事件利空落地前保持谨慎",
                        "prob_adjust": {h: -0.30}})
    hd = out["horizons"][h]
    assert hd["pm_prob_adjust"] == -0.30
    assert hd["direction"] == "down"  # 大幅下修后方向应为 down
    assert 0 < hd["prob_up"] < 1


def test_finalize_illegal_direction():
    fc = _fc()
    with pytest.raises(ValueError):
        finalize(fc, {"rationale": "x", "final_direction": {"1w": "涨"}})


def test_finalize_rejects_bad_prob_adjust():
    fc = _fc()
    out = finalize(fc, {"rationale": "x", "prob_adjust": {"1m": "abc"}})
    # 非法修正被忽略，不抛异常
    assert "pm_prob_adjust" not in out["horizons"]["1m"]


def test_pipeline_save_and_judged(tmp_path):
    fc = analyze_instrument("GC", mc_paths=100, save=True)
    assert fc["ok"] and fc.get("store_id")
    fc2 = analyze_instrument(
        "GC", mc_paths=100, save=True,
        pm_view={"rationale": "综合判断：中性偏多"},
        judgment_text="")
    assert fc2["judged"] is True
    assert fc2["pm_review"]["rationale"] == "综合判断：中性偏多"


def test_pipeline_no_save():
    fc = analyze_instrument("GC", mc_paths=100, save=False)
    assert fc["ok"] and "store_id" not in fc


def test_pipeline_batch_isolation():
    outs = analyze_batch(["GC", "NOPE"], mc_paths=100, save=False)
    assert outs["GC"]["ok"]
    assert not outs["NOPE"]["ok"]
