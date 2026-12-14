#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 CLI 测试（离线）。"""
import json

import pytest

import gold_cli


def test_fetch(capsys):
    gold_cli.main(["fetch", "--instruments", "XAU", "--days", "50"])
    out = capsys.readouterr().out
    assert "XAU" in out and "sample" in out


def test_quote(capsys):
    gold_cli.main(["quote", "--instruments", "GC"])
    out = capsys.readouterr().out
    assert "GC" in out


def test_factors(capsys):
    gold_cli.main(["factors", "--instruments", "GC"])
    out = capsys.readouterr().out
    assert "因子总分" in out
    assert "实际利率" in out or "美元" in out


def test_factors_json(capsys):
    gold_cli.main(["factors", "--instruments", "GC", "--json"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert "GC" in data and len(data["GC"]["factors"]) == 8


def test_analyze(capsys):
    gold_cli.main(["analyze", "--instruments", "GC", "--mc-paths", "100",
                   "--horizons", "1w,1y"])
    out = capsys.readouterr().out
    assert "未来1周" in out and "未来1年" in out


def test_analyze_with_pm(capsys):
    gold_cli.main(["analyze", "--instruments", "GC", "--mc-paths", "100",
                   "--pm-rationale", "研判：中性偏多，等待FOMC"])
    out = capsys.readouterr().out
    assert "投研经理" in out and "FOMC" in out


def test_analyze_json(capsys):
    gold_cli.main(["analyze", "--instruments", "GC", "--mc-paths", "100",
                   "--horizons", "1w", "--json", "--no-save"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert data["GC"]["ok"]


def test_history(capsys):
    gold_cli.main(["history", "--span", "200y"])
    out = capsys.readouterr().out
    assert "200y" in out and "实际" in out
    assert "固定价" in out or "金本位" in out


def test_history_json(capsys):
    gold_cli.main(["history", "--span", "5y", "--json"])
    out = capsys.readouterr().out
    data = json.loads(out[out.index("{"):])
    assert data["span"] == "5y"


def test_history_invalid(capsys):
    gold_cli.main(["history", "--span", "2w"])
    out = capsys.readouterr().out
    assert "不支持" in out


def test_track_lifecycle(capsys):
    gold_cli.main(["analyze", "--instruments", "GC", "--mc-paths", "100",
                   "--horizons", "1w"])
    capsys.readouterr()
    gold_cli.main(["track"])
    out = capsys.readouterr().out
    assert "GC" in out and "1w" in out
    # 命中率统计只计已复盘预测：刚保存未到期 → n=0 但结构完整
    gold_cli.main(["track", "--stats"])
    out = capsys.readouterr().out
    stats = json.loads(out[out.index("{"):])
    assert "n" in stats and "by_horizon" in stats
    # 无到期待复盘
    gold_cli.main(["track", "--iid", "GC", "--resolve", "2700"])
    out = capsys.readouterr().out
    assert "无到期" in out


def test_track_resolve_needs_args(capsys):
    gold_cli.main(["track", "--resolve", "2700"])
    out = capsys.readouterr().out
    assert "--iid" in out


def test_backtest(capsys):
    gold_cli.main(["backtest", "--instruments", "GC", "--horizon", "1m",
                   "--folds", "4"])
    out = capsys.readouterr().out
    assert "回测" in out


def test_unknown_instrument_friendly(capsys):
    gold_cli.main(["fetch", "--instruments", "NOTREAL"])
    out = capsys.readouterr().out
    assert "可用标的" in out or "未知" in out
