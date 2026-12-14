#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.3.0 回归测试：锁住本次修复的阻断缺陷与新增能力。

覆盖：报告命令断裂、因子权重稀释、金银比错标的、置信度跨周期混算、
P10/P90 空间混用、prob_adjust 覆盖经理方向、数据质量分级与降级链、
本地价格库兜底、新报价后端、输出目录守卫、preflight 脚本。
"""
from pathlib import Path
import importlib.util
import json
import os
import sys

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR))

from gold_advisor import config, instruments as inst  # noqa: E402
from gold_advisor import data_prices as prices  # noqa: E402
from gold_advisor import factors_correlated as correlated  # noqa: E402
from gold_advisor import judgment_judgment as judgment  # noqa: E402
from gold_advisor import models_ensemble as ensemble  # noqa: E402
from gold_advisor import models_monte_carlo as mc  # noqa: E402


def _klines(closes, start_day=1):
    rows = []
    for i, c in enumerate(closes):
        rows.append({"date": f"2026-{(i % 28) + 1:02d}-{start_day:02d}",
                     "open": c, "high": c * 1.01, "low": c * 0.99,
                     "close": c, "vol": 1.0})
    return rows


def _rising(n=120, base=2600.0, step=1.0):
    return [base + i * step for i in range(n)]


# ══════════════════════════════════════════════════════════════
# 1. 报告命令断裂（BLOCKER：format= vs fmt=）
# ══════════════════════════════════════════════════════════════

def test_build_report_accepts_fmt_and_format_alias():
    """build_report 形参是 fmt；format 必须作为别名兼容，否则 CLI 100% 崩。"""
    from gold_advisor import reports_builder as rb
    sig = inspect_params(rb.build_report)
    assert "fmt" in sig, "build_report 必须保留 fmt 形参"
    # format 别名：不应抛 TypeError
    try:
        rb.build_report(format="nonexistent-format-xyz")
    except TypeError as e:
        pytest.fail(f"build_report 不应因 format= 抛 TypeError: {e}")
    except ValueError:
        pass  # 未知格式报错是预期的


def inspect_params(fn):
    import inspect
    return list(inspect.signature(fn).parameters)


def test_analyze_batch_accepts_pm_views():
    """analyze_batch 必须支持 pm_views 字典（报告层按标的注入判断层）。"""
    from gold_advisor.pipeline import analyze_batch
    out = analyze_batch(["GC"], pm_views={}, mc_paths=10)
    assert "GC" in out
    assert "unexpected keyword argument" not in str(out["GC"].get("error", ""))


# ══════════════════════════════════════════════════════════════
# 2. 因子权重稀释（BLOCKER：幽灵零因子）
# ══════════════════════════════════════════════════════════════

def test_no_factor_dilution_when_factors_unavailable():
    """factors_ok=0 时，因子项不得进入加权分母稀释技术/ARIMA 信号。"""
    closes = _rising(n=200, base=2600.0, step=1.5)
    fc = ensemble.run_forecast("GC", mc_paths=100, ctx={
        "klines": _klines(closes),
        "factor_result": {"total": 0.0, "signal": "中性", "factors_ok": 0},
    })
    assert fc["ok"]
    for h, hd in fc["horizons"].items():
        assert hd["factor_effective"] is False, f"{h} 不应有有效因子项"
        assert "factor" not in hd["model_ests"], f"{h} 幽灵零因子仍在模型票型里"
        assert "factor" not in hd["weights"], f"{h} 幽灵零因子仍占用权重"


def test_factor_present_when_data_available():
    fc = ensemble.run_forecast("GC", mc_paths=100, ctx={
        "klines": _klines(_rising(n=200)),
        "factor_result": {"total": 30.0, "signal": "看多", "factors_ok": 7},
    })
    assert fc["ok"]
    hd = fc["horizons"]["1m"]
    assert hd["factor_effective"] is True
    assert "factor" in hd["model_ests"]


# ══════════════════════════════════════════════════════════════
# 3. 金银比用错标的（MAJOR）
# ══════════════════════════════════════════════════════════════

def test_correlated_ratio_does_not_use_target_klines_as_gold(monkeypatch):
    """目标不是 GC 时，绝不能用目标自身 K 线冒充金价算金银比。"""
    import gold_advisor.factors_correlated as fc_mod
    fetched = {}

    def fake_fetch(iid, days=60):
        fetched[iid] = True
        if iid == "GC":
            return {"rows": _klines(_rising(n=60, base=2600.0, step=0.2))}
        return {"rows": _klines([31.0] * 60)}

    monkeypatch.setattr(fc_mod, "fetch_history", fake_fetch)
    ctx = {
        "klines": _klines(_rising(n=120, base=600.0, step=4.0)),  # ETF 暴涨
        "vix_rows": _klines([30.0] * 30),
        "spx_rows": _klines([6000.0] * 60),
        "silver_rows": _klines([31.0] * 60),
        "wti_rows": _klines([70.0] * 60),
    }
    r = correlated.score("ETF_518880", ctx=ctx)
    assert r["data_ok"]
    # 必须真的去取了 GC 序列，而不是用目标 K 线顶替
    assert fetched.get("GC") is True, "金银比分量应回落到真实 GC 序列"
    # 目标涨幅 80% 不应把金银比打满 +20
    assert abs(r["detail"].get("score_ratio", 0)) < 20.0


def test_correlated_uses_injected_gc_rows_when_present(monkeypatch):
    """ctx 里注入了真 gc_rows 时应直接用，不该重新联网。"""
    import gold_advisor.factors_correlated as fc_mod
    called = {"n": 0}

    def fake_fetch(iid, days=60):
        called["n"] += 1
        return {"rows": []}

    monkeypatch.setattr(fc_mod, "fetch_history", fake_fetch)
    ctx = {
        "vix_rows": _klines([30.0] * 30),
        "spx_rows": _klines([6000.0] * 60),
        "gc_rows": _klines(_rising(n=60, base=2600.0, step=1.0)),
        "silver_rows": _klines([31.0] * 60),
        "wti_rows": _klines([70.0] * 60),
    }
    r = correlated.score("GC", ctx=ctx)
    assert r["data_ok"]
    assert called["n"] == 0, "注入了 gc_rows 时不应联网取数"


# ══════════════════════════════════════════════════════════════
# 4. 置信度一致性（原实现跨 1w~1y 混池 → 恒判"低"）
# ══════════════════════════════════════════════════════════════

def test_confidence_agreement_computed_within_horizon():
    """同一周期内两模型完全一致时，一致度应高，不应被跨周期混池稀释。"""
    agrees = [0.9, 0.9, 0.9, 0.9, 0.9]
    assert ensemble._confidence(agrees, 4, 8) == "高"


def test_confidence_no_models_is_low():
    assert ensemble._confidence([], 1, 0) == "低"


def test_confidence_disagreement_is_low():
    assert ensemble._confidence([0.0, 0.0, 0.0], 4, 8) == "低"


# ══════════════════════════════════════════════════════════════
# 5. P10/P90 空间混用（对数分位加到算术均值）
# ══════════════════════════════════════════════════════════════

def test_p90_not_systematically_overstated():
    """长周期下 P90 不得因对数/算术混用而系统性偏高。"""
    closes = _rising(n=250, base=2600.0, step=2.0)
    fc = ensemble.run_forecast("GC", mc_paths=300, ctx={
        "klines": _klines(closes),
        "factor_result": {"total": 20.0, "signal": "看多", "factors_ok": 8},
        "seed": 7,
    })
    assert fc["ok"]
    for h, hd in fc["horizons"].items():
        assert hd["p10_pct"] <= hd["p50_pct"] <= hd["p90_pct"], \
            f"{h} 分位必须单调递增"
        # P50 应贴近集成均值（MC 只提供形状，中心由 mean 决定）
        assert abs(hd["p50_pct"] - hd["expected_ret_pct"]) < 3.0, \
            f"{h} P50 与预期收益偏离过大"
        # 区间不得宽到离谱（对数/算术混用的典型症状是 P90 翻倍）
        assert hd["p90_pct"] - hd["p10_pct"] < 60.0, f"{h} 区间异常宽"


def test_monte_carlo_bootstrap_reaches_last_return():
    """bootstrap 上界 off-by-one：最新一根收益必须能被采到。

    构造 60 根收益，只有最后一根极端。BLOCK=5 → 起点 0..55，
    起点 55 的块覆盖最后一根；旧实现 randrange(0, n-BLOCK) 上界不含端点
    → 起点最多 54 → 最后一根永远采不到。
    1y 周期要走 51 个块，P(至少一个块起点=55) ≈ 60%，q90 会被明显拉高。
    """
    rets = [0.01] * 59 + [0.50]
    out = mc.bootstrap_quantiles(rets, paths=400, seed=3)
    q90_1y = out["1y"]["q90"]
    assert q90_1y > 0.05, f"bootstrap 采不到最新一根收益（1y q90={q90_1y}）"


# ══════════════════════════════════════════════════════════════
# 6. prob_adjust 覆盖经理方向（MAJOR）
# ══════════════════════════════════════════════════════════════

def _fc_fixture():
    fc = ensemble.run_forecast("GC", mc_paths=50, ctx={
        "klines": _klines(_rising(n=150)),
        "factor_result": {"total": 20.0, "signal": "看多", "factors_ok": 7},
    })
    return fc


def test_prob_adjust_does_not_override_pm_final_direction():
    """经理显式方向是"方向否决"，prob_adjust 不得静默覆盖它。"""
    fc = _fc_fixture()
    out = judgment.finalize(fc, {
        "rationale": "经理明确看空",
        "final_direction": {"1m": "down"},
        "prob_adjust": {"1m": 0.30},   # 抬高概率 → 推导方向会变 up
    })
    hd = out["horizons"]["1m"]
    assert hd["direction"] == "down", "经理显式方向被 prob_adjust 静默覆盖"
    assert "direction_conflict" in hd, "冲突应留痕供人工复核"
    assert hd["direction_conflict"]["pm_direction"] == "down"


def test_prob_adjust_alone_can_flip_direction():
    fc = _fc_fixture()
    out = judgment.finalize(fc, {
        "rationale": "下调概率",
        "prob_adjust": {"1m": -0.5},
    })
    assert "pm_prob_adjust" in out["horizons"]["1m"]


def test_finalize_requires_rationale():
    fc = _fc_fixture()
    with pytest.raises(ValueError):
        judgment.finalize(fc, {"rationale": "  "})


# ══════════════════════════════════════════════════════════════
# 7. 数据质量分级与降级链
# ══════════════════════════════════════════════════════════════

def test_fetch_history_marks_data_quality(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE", raising=False)
    monkeypatch.setattr("gold_advisor.data_em_push2.fetch_em_klines",
                        lambda secid, days=250: [])
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_history",
                        lambda symbol, days=250: [])
    r = prices.fetch_history("GC", days=60)
    assert r.get("data_quality") in ("live", "local", "cached", "stale",
                                     "mock", "none")
    assert r.get("data_quality") == "mock", "网络全挂时应落到 mock"


def test_local_store_used_before_sample(monkeypatch, tmp_path):
    """网络全挂时，本地价格库必须优先于样例假数据。"""
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE", raising=False)
    monkeypatch.setenv("GOLD_ADVISOR_DB_PATH", str(tmp_path / "h.db"))
    monkeypatch.setattr("gold_advisor.data_em_push2.fetch_em_klines",
                        lambda secid, days=250: [])
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_history",
                        lambda symbol, days=250: [])
    from gold_advisor import data_price_store as ps
    rows = [{"date": f"2026-08-{d:02d}", "open": 100, "high": 101,
             "low": 99, "close": 100 + d, "vol": 1}
            for d in range(1, 21)]
    ps.upsert_rows("GC", rows, source="unit-test")
    r = prices.fetch_history("GC", days=60)
    assert r["data_quality"] == "local"
    assert r["source"] == "local_store"
    assert len(r["rows"]) == 20


def test_quality_warning_text():
    assert "mock" in prices.quality_warning("mock").lower() or \
        "假数据" in prices.quality_warning("mock")
    assert prices.quality_warning("live") == ""
    assert prices.quality_warning("stale")


def test_use_local_store_config_switch():
    assert "use_local_store" in config.load_config()["data_source"]


# ══════════════════════════════════════════════════════════════
# 8. 新报价后端（新浪/腾讯/gold-api）
# ══════════════════════════════════════════════════════════════

def test_sina_quote_backend_registered():
    xau = inst.get_instrument("XAU")
    qb = xau.get("quote_backends") or []
    kinds = {b["kind"] for b in qb}
    assert "sina" in kinds and "tencent" in kinds and "goldapi" in kinds


def test_sina_field_parser():
    from gold_advisor import data_sina_client as sc
    raw = ('var hq_str_hf_XAU="4134.52,4140.450,4134.52,4134.87,4155.32,'
           '4111.58,23:27:00,4140.45,4143.42,0,0,0,2026-10-20,伦敦金";')
    q = sc._parse_hf_fields(raw, "hf_XAU")
    assert q["price"] == 4134.52
    assert q["high"] == 4155.32
    assert q["low"] == 4111.58
    assert q["prev_close"] == 4140.45
    assert q["open"] == 4143.42
    assert q["date"] == "2026-10-20"
    assert q["chg_pct"] < 0


def test_sina_parser_rejects_garbage():
    from gold_advisor import data_sina_client as sc
    assert sc._parse_hf_fields("", "hf_XAU") is None
    assert sc._parse_hf_fields('var hq_str_hf_XAU="";', "hf_XAU") is None
    assert sc._parse_hf_fields('var hq_str_hf_XAU="0,0,0";',
                               "hf_XAU") is None


def test_fetch_quote_falls_back_to_local_store(monkeypatch, tmp_path):
    """所有网络报价失败时，本地库末值应优先于样例假数据。"""
    monkeypatch.delenv("GOLD_ADVISOR_OFFLINE", raising=False)
    monkeypatch.setenv("GOLD_ADVISOR_DB_PATH", str(tmp_path / "h.db"))
    monkeypatch.setattr("gold_advisor.data_em_push2.fetch_em_quote",
                        lambda secid: {})
    monkeypatch.setattr("gold_advisor.data_yf_client.fetch_yf_quote",
                        lambda symbol: {})
    monkeypatch.setattr("gold_advisor.data_sina_client.fetch_sina_quote",
                        lambda symbol: {})
    monkeypatch.setattr("gold_advisor.data_sina_client.fetch_tencent_quote",
                        lambda symbol: {})
    monkeypatch.setattr("gold_advisor.data_sina_client.fetch_goldapi_quote",
                        lambda symbol: {})
    from gold_advisor import data_price_store as ps
    ps.upsert_rows("GC", [{"date": "2026-08-19", "open": 100, "high": 101,
                            "low": 99, "close": 123.4, "vol": 1}],
                   source="unit-test")
    q = prices.fetch_quote("GC", consistency_check=False)
    assert q["price"] == 123.4
    assert q["source"] == "local_store"
    assert q["data_quality"] == "local"


# ══════════════════════════════════════════════════════════════
# 9. 输出目录守卫（二进制禁止入包）
# ══════════════════════════════════════════════════════════════

def test_output_path_inside_skill_dir_rejected():
    with pytest.raises(ValueError):
        config.assert_output_path_allowed(SKILL_DIR / "reports")


def test_output_path_outside_skill_dir_allowed(tmp_path):
    config.assert_output_path_allowed(tmp_path)


def test_relative_output_dir_not_resolved_into_skill_dir():
    """相对 output.dir 不得再拼到 SKILL_DIR（原实现会写进包内）。"""
    cfg = {"output": {"dir": "reports"}}
    resolved = config.resolve_output_dir(cfg)
    assert str(SKILL_DIR) not in str(resolved)


# ══════════════════════════════════════════════════════════════
# 10. preflight 脚本
# ══════════════════════════════════════════════════════════════

def test_preflight_script_exists_and_runs():
    p = SKILL_DIR / "scripts" / "preflight.py"
    assert p.exists(), "缺少 scripts/preflight.py"
    spec = importlib.util.spec_from_file_location("ga_preflight", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "run_probe")
    assert hasattr(mod, "check_python")
    # 解释器探测必须能在当前进程内完成（不依赖子进程）
    py = mod.check_python()
    assert py["current"]["version"]
    assert isinstance(py["current"]["ok"], bool)


def test_preflight_clean_env_strips_pythonhome(monkeypatch):
    import os
    p = SKILL_DIR / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location("ga_preflight2", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # 用 monkeypatch 设环境变量：测试结束后自动还原。
    # （直接写 os.environ 会把 PYTHONHOME 泄漏给后续所有子进程）
    monkeypatch.setenv("PYTHONHOME", "C:/bogus")
    monkeypatch.setenv("PYTHONPATH", "C:/bogus/lib")
    env = mod._clean_env()
    assert "PYTHONHOME" not in env
    assert "PYTHONPATH" not in env


# ══════════════════════════════════════════════════════════════
# 11. 因子标定与文案
# ══════════════════════════════════════════════════════════════

def test_policy_event_window_matches_frequency():
    """日频 DFF：窗口应按自然日换算，文案不得写"3期"。"""
    from gold_advisor import factors_policy_event as pe
    series = [{"date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
               "value": 5.0 - i * 0.001} for i in range(120)]
    r = pe.score(ctx={"dff": series})
    assert r["data_ok"]
    assert r["detail"]["rate_window"], "应记录实际观测窗口"
    # 一次 25bp 级别的变动不应打满 ±50
    assert abs(r["detail"]["score_rate_path"]) <= 50.0


def test_real_rate_window_label_follows_actual_window():
    from gold_advisor import factors_real_rate as rr
    monthly = [{"date": f"{2019 + i // 12}-{i % 12 + 1:02d}-01",
                "value": 1.0 + i * 0.02} for i in range(24)]
    r = rr.score(ctx={"dfii10": monthly})
    assert r["data_ok"]
    assert r["detail"]["chg_window_months"] in (3, 10)
    if r["detail"]["chg_window_months"] == 10:
        assert "10月变动" in r["note"]


def test_technical_high_window_adapts_to_sample():
    from gold_advisor import factors_technical as tech
    r = tech.score(ctx={"klines": _klines(_rising(n=120))})
    assert r["data_ok"]
    assert r["detail"]["high_window_days"] == 120


# ══════════════════════════════════════════════════════════════
# 13. 数据质量诚实性（样例假数据必须被披露）
# ══════════════════════════════════════════════════════════════

def test_forecast_carries_data_quality(monkeypatch):
    """预测结果必须带 data_quality，否则下游无法披露假数据。"""
    monkeypatch.setenv("GOLD_ADVISOR_OFFLINE", "1")
    fc = ensemble.run_forecast("GC", mc_paths=50, ctx={
        "klines": _klines(_rising(n=150)),
        "factor_result": {"total": 10.0, "signal": "中性", "factors_ok": 6},
    })
    assert fc["ok"]
    assert "data_quality" in fc
    assert "data_source" in fc


def test_forecast_marks_mock_when_offline(monkeypatch):
    """离线（sample 降级）时 data_quality 必须是 mock，不是 live。"""
    monkeypatch.setenv("GOLD_ADVISOR_OFFLINE", "1")
    monkeypatch.setattr("gold_advisor.data_prices.load_hist_sample",
                        lambda iid: _klines(_rising(n=150)))
    fc = ensemble.run_forecast("GC", mc_paths=50, ctx={
        "factor_result": {"total": 10.0, "signal": "中性", "factors_ok": 6},
    })
    assert fc["ok"]
    assert fc["data_quality"] == "mock"


def test_cli_summary_prints_quality_warning(capsys):
    """CLI 输出必须对非 live 数据显著告警。"""
    scripts_dir = str(SKILL_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import gold_cli
    fc = {"ok": True, "iid": "GC", "name": "COMEX黄金期货", "spot": 100.0,
          "currency": "USD", "factor_total": 0, "factor_signal": "中性",
          "confidence": "低", "data_quality": "mock", "data_source": "sample",
          "as_of": "2026-08-19",
          "horizons": {"1m": {"zh": "未来1个月", "direction": "neutral",
                              "expected_ret_pct": 0.0, "p10_pct": -1.0,
                              "p90_pct": 1.0, "prob_up": 0.5,
                              "target_range": [99, 101]}}}
    gold_cli._print_fc_summary(fc)
    out = capsys.readouterr().out
    assert "数据质量" in out, f"CLI 未输出数据质量提示: {out[:300]}"
    assert "mock" in out
    assert "假数据" in out, "样例假数据必须明确写出"


def test_report_document_contains_quality_warning():
    """报告正文必须在结论前披露数据质量。"""
    from gold_advisor import reports_document as doc
    fc = {"iid": "GC", "name": "COMEX黄金期货", "ok": True, "spot": 100.0,
          "currency": "USD", "as_of": "2026-08-19", "data_quality": "mock",
          "data_source": "sample", "factor_total": 0, "factor_signal": "中性",
          "models_ok": 2, "confidence": "低", "factor_detail": [],
          "horizons": {}}
    ir = doc.build_document({"GC": fc}, depth="quick")
    texts = " ".join(str(b.get("text", "")) + str(b.get("note", ""))
                     for b in ir["blocks"])
    assert "数据质量" in texts, "报告未披露数据质量"
    assert "sample" in texts
    # 快照表头也要有数据质量列
    tables = [b for b in ir["blocks"] if b.get("type") == "table"]
    assert any("数据质量" in (t.get("header") or []) for t in tables)


# ══════════════════════════════════════════════════════════════
# 14. 统一命中率口径
# ══════════════════════════════════════════════════════════════

def test_hitrule_shared_by_store_and_backtest():
    from gold_advisor import hitrule
    assert hitrule.judge_hit("up", 1.0) == 1
    assert hitrule.judge_hit("up", -1.0) == 0
    assert hitrule.judge_hit("down", -1.0) == 1
    # 中性带按周期缩放：1y 的中性带比 1w 宽
    assert hitrule.neutral_band_pct("1y") > hitrule.neutral_band_pct("1w")
    assert hitrule.judge_hit("neutral", 0.4, horizon="1w") == 1
    assert hitrule.judge_hit("neutral", 4.0, horizon="1w") == 0
    # 无方向判断（预测恰好 0）→ 不计入样本
    assert hitrule.judge_hit(None, 0.0, predicted_ret_pct=0.0) is None


def test_backtest_excludes_zero_prediction():
    """退化模型预测恰好 0 时不得白拿命中。"""
    from gold_advisor import models_backtest as bt
    import gold_advisor.models_backtest as mod
    orig = mod._predict
    mod._predict = lambda *a, **k: 0.0
    try:
        closes = _rising(n=300, base=2600.0, step=1.0)
        o = bt.backtest_model(closes, "technical", "1m", folds=4)
        assert o["n"] == 0, "预测为 0 的折不应计入样本"
        assert o["hit_rate"] is None
    finally:
        mod._predict = orig


def test_followup_uses_mature_at_price(monkeypatch, tmp_path):
    """复盘实现价应优先取到期日收盘价，而不是当前价。"""
    monkeypatch.setenv("GOLD_ADVISOR_DB_PATH", str(tmp_path / "h.db"))
    from gold_advisor import data_price_store as ps
    from gold_advisor import kb_followup as fu
    ps.upsert_rows("GC", [{"date": "2026-08-19", "open": 100, "high": 101,
                            "low": 99, "close": 150.0, "vol": 1}],
                   source="unit-test")
    assert fu.price_at_date("GC", "2026-08-19") == 150.0
    # 超容忍窗口 → 不硬凑，返回 None 走回退
    assert fu.price_at_date("GC", "2026-09-30") is None
    assert fu.price_at_date("GC", "bad-date") is None


def test_calibration_n_matches_bucket_sum():
    from gold_advisor import kb_followup as fu
    cal = fu.calibration()
    assert cal["n"] == sum(b["n"] for b in cal["buckets"])


# ══════════════════════════════════════════════════════════════
# 16. 不得产生 .pyc（上传系统拒收二进制，整个包会传不上去）
# ══════════════════════════════════════════════════════════════

def test_entry_scripts_disable_bytecode_writing():
    """入口脚本必须设置 sys.dont_write_bytecode。

    背景：__pycache__/*.pyc 会被上传系统判为"不支持的文件类型"，
    导致整个 skill 目录传不上去。根治办法是从源头不写 .pyc。
    """
    for rel in ("scripts/gold_cli.py", "scripts/kb_cli.py",
                "scripts/preflight.py", "scripts/mcp_server.py"):
        text = (SKILL_DIR / rel).read_text(encoding="utf-8")
        assert "dont_write_bytecode" in text, f"{rel} 未禁用字节码写入"


def test_package_init_disables_bytecode_writing():
    text = (SKILL_DIR / "gold_advisor" / "__init__.py").read_text(
        encoding="utf-8")
    assert "dont_write_bytecode" in text


def test_runtests_disables_bytecode_writing():
    text = (SKILL_DIR / "runtests.py").read_text(encoding="utf-8")
    assert "PYTHONDONTWRITEBYTECODE" in text


def test_importing_package_does_not_write_pyc(tmp_path):
    """真跑一次 import，确认磁盘上没有新增 .pyc。"""
    import os
    import subprocess
    import sys
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, r'%s');"
         "import gold_advisor; print(gold_advisor.VERSION)" % str(SKILL_DIR)],
        capture_output=True, text=True, timeout=120, env=env,
        encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr[:300]
    from gold_advisor import VERSION
    assert VERSION in r.stdout


def test_build_script_excludes_bytecode():
    """打包脚本必须排除 __pycache__/*.pyc（产物干净）。"""
    text = (SKILL_DIR / "build_expert_package.py").read_text(encoding="utf-8")
    assert "__pycache__" in text
    assert "*.pyc" in text


def test_source_folder_is_binary_free():
    """上传闸门：源目录内不得存在任何二进制文件。

    上传系统会扫描整个目录，.pyc/.png/.db 等一律判为"不支持的文件类型"并拒收
    整包，且报错只列出前几个，容易误判为"zip 不干净"。真正的闸门是包根全量扫描，
    因此这里不跳过 __pycache__/.pytest_cache（它们正是被拒的对象），只跳过 .git。
    """
    binary_suffixes = {
        ".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp",
        ".db", ".sqlite", ".sqlite3", ".zip", ".gz", ".tar", ".whl",
        ".dll", ".so", ".pyd", ".exe", ".pdf", ".docx", ".pptx",
        ".ttf", ".otf", ".woff", ".woff2",
    }
    offenders = []
    for dirpath, dirnames, filenames in os.walk(SKILL_DIR):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for d in list(dirnames):
            if d in {"__pycache__", ".pytest_cache"}:
                offenders.append(os.path.relpath(
                    os.path.join(dirpath, d), SKILL_DIR).replace("\\", "/") + "/")
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), SKILL_DIR).replace("\\", "/")
            if rel == "assets/cover.png":
                continue  # README 功能配图：唯一豁免的文档资产
            if os.path.splitext(fn)[1].lower() in binary_suffixes:
                offenders.append(rel)
    assert not offenders, (
        "源目录存在二进制文件，上传会被整包拒收；"
        "清理：find . -name '__pycache__' -type d -exec rm -rf {} + "
        "并删除 .pytest_cache\n  " + "\n  ".join(sorted(offenders)))


# ══════════════════════════════════════════════════════════════
# 15. KB 读回不再执行任意代码（安全回归）
# ══════════════════════════════════════════════════════════════

def test_kb_render_does_not_eval_arbitrary_code():
    from gold_advisor import kb_render as kr
    payload = "<!-- gold-forecast: (__import__('os').getcwd()) -->"
    try:
        out = kr.parse_machine_line(payload)
    except Exception:
        out = None
    assert out is None, "恶意 payload 必须被拒绝而不是执行"


def test_kb_render_parses_normal_payload():
    from gold_advisor import kb_render as kr
    payload = ("<!-- gold-forecast: {'iid': 'GC', 'horizon': '1m'} -->")
    out = kr.parse_machine_line(payload)
    assert out and out.get("iid") == "GC"
