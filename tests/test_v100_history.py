#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 长史数据集与200年分析测试。"""
from pathlib import Path

import gold_advisor.data_long_history as lh
from gold_advisor.data_long_history import SPAN_YEARS, analyze_span, load_long_history, percentile_of_current, regimes_summary, splice_live

SKILL_DIR = Path(__file__).resolve().parents[1]


def setup_function(fn):
    lh.reset_memo()


def test_bundled_csv_integrity():
    p = SKILL_DIR / "data" / "gold_long_history_1800.csv"
    assert p.exists(), "随包长史CSV缺失"
    lines = p.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 226  # 表头 + 1800-2024 共225行
    assert lines[0] == "date,price_usd,cpi_1982_84,regime,source"


def test_cb_csv_integrity():
    p = SKILL_DIR / "data" / "central_bank_gold.csv"
    assert p.exists()
    text = p.read_text(encoding="utf-8")
    assert "world_net_purchase,2022,1082" in text  # 2022 购金潮
    assert "holder,美国,8133.5" in text


def test_load_long_history():
    rows = load_long_history()
    assert len(rows) == 225
    assert rows[0]["date"] == "1800" and rows[0]["price"] == 19.39
    assert rows[-1]["date"] == "2024"
    # 升序
    years = [int(r["date"][:4]) for r in rows]
    assert years == sorted(years)
    # 实际价格 = 名义/CPI×100
    r2024 = rows[-1]
    assert abs(r2024["real_price"] - 2388.90 / 313.7 * 100) < 0.05
    # 时代标注
    by_year = {r["date"]: r["regime"] for r in rows}
    assert by_year["1900"] == "gold_standard"
    assert by_year["1950"] == "bretton_woods"
    assert by_year["2020"] == "free_float"


def test_analyze_span_200y():
    a = analyze_span("200y")
    # 回看窗口语义：数据末端(2024)回看200年 → 1824 起
    assert a["start"]["date"] == "1824"
    assert a["end"]["date"] == "2024"
    # 20.67 → 2388.9 ≈ +11456%
    assert a["total_chg_pct"] > 11000
    # 200 年复利约 2.4%/年
    assert a["cagr_pct"] > 1.8 and a["cagr_pct"] < 3.0
    # 含固定价时代 → 必须给警示
    assert "固定价" in a["fixed_price_warning"]
    assert "金本位" in "".join(a["regimes_covered"])
    assert a["data_points"] == 201
    assert a["price_series"]["dates"][0] == "1824"


def test_analyze_span_5y_modern():
    a = analyze_span("5y")
    assert a["start"]["date"] == "2019" or a["start"]["date"] == "2020"
    assert a["end"]["date"] == "2024"
    assert a["fixed_price_warning"] == ""
    assert a["total_chg_pct"] > 50  # 2019~2024 金价大涨


def test_analyze_span_real_price():
    a = analyze_span("50y")
    # 1975-2024 通胀调整后仍应显著为正
    assert a["real_total_chg_pct"] is not None
    assert a["years"] >= 49


def test_analyze_span_all_and_invalid():
    a = analyze_span("all")
    assert a["start"]["date"] == "1800"
    bad = analyze_span("2w")
    assert "error" in bad and "hint" in bad


def test_regimes_summary():
    rs = regimes_summary()
    assert set(rs) == {"gold_standard", "bretton_woods", "free_float"}
    gs = rs["gold_standard"]
    assert gs["start"]["price"] == 19.39
    assert gs["end"]["price"] == 20.67
    # 金本位时代名义涨幅极小（~6.6%），实际购买力基本持平
    assert gs["total_chg_pct"] < 10
    assert abs(gs["real_total_chg_pct"]) < 10
    bw = rs["bretton_woods"]
    # 区间内官方平价恒为 $35 → 名义 0%，通胀调整后大幅缩水
    assert bw["total_chg_pct"] < 5
    assert bw["real_total_chg_pct"] < -50
    ff = rs["free_float"]
    assert ff["avg_annual_ret_pct"] > 5  # 1968 起 CAGR 约 7-8%
    assert ff["max_drawdown_pct"] < -30  # 1980-1999 大熊市


def test_percentile_of_current():
    r = percentile_of_current(2388.9)
    assert r["percentile_since_1968"] == 100.0
    assert r["nominal_peak"] == 2388.9
    assert r["off_peak_pct"] == 0.0
    r2 = percentile_of_current(100.0)  # 低于1970s多数年份
    assert r2["percentile_since_1968"] < 30


def test_splice_live():
    rows = load_long_history()
    orig_fetch = lh.fetch_history
    lh.fetch_history = lambda iid, days=30: {
        "rows": [
            {"date": "2024-12-31", "close": 999.0},   # 应被忽略(≤2024)
            {"date": "2026-09-01", "close": 3900.5},  # 拼接
        ]}
    try:
        out = splice_live(rows)
    finally:
        lh.fetch_history = orig_fetch
    assert out[-1]["date"] == "2026-09-01"
    assert out[-1]["price"] == 3900.5
    assert out[-1]["source"] == "live"
    # 不影响 memo 缓存本体
    assert load_long_history()[-1]["date"] == "2024"


def test_splice_live_no_live_data():
    rows = load_long_history()
    orig_fetch = lh.fetch_history
    lh.fetch_history = lambda iid, days=30: {"rows": []}
    try:
        assert splice_live(rows) == rows
    finally:
        lh.fetch_history = orig_fetch


def test_span_years_table():
    assert SPAN_YEARS["200y"] == 200
    assert SPAN_YEARS["all"] is None
    # 短于3y的周期不属于长史模块（走实时K线）
    for near in ("1w", "1m", "3m", "6m", "1y"):
        assert near not in SPAN_YEARS
