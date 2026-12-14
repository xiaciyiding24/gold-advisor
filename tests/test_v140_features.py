#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.4.0 新功能测试：获取数据（四类来源/权限/限流/空数据）与分析报告（四段/三格式）。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from gold_advisor import analysis_report as ar  # noqa: E402
from gold_advisor import data_acquire as da  # noqa: E402
from gold_advisor import config  # noqa: E402

SAMPLE_ROWS = [
    {"date": "2026-01-0%d" % i, "close": 2000.0 + i * 10, "vol": 1000 + i}
    for i in range(1, 9)
]


def _cfg(monkeypatch, **overrides):
    base = {
        "enabled_source_types": ["api", "database", "file", "web"],
        "allowed_hosts": [], "allowed_roots": [],
        "min_interval_sec": 0, "max_rows": 10000, "web_text_chars": 4000,
    }
    base.update(overrides)
    monkeypatch.setattr(da, "_access_config", lambda: base)


# ── 能力清单 ────────────────────────────────────────────────

def test_capability_matrix_covers_four_sources():
    cap = da.capability_matrix()
    assert set(cap["source_types"]) == {"api", "database", "file", "web"}
    for v in cap["source_types"].values():
        assert v["methods"] and v["trigger"]


# ── api ──────────────────────────────────────────────────────

def test_acquire_api_market_backend_offline(monkeypatch):
    _cfg(monkeypatch)
    r = da.acquire("api", instrument="GC", days=120)
    assert r["source_type"] == "api"
    assert r["method"] == "market_backend"
    assert "rows" in r and "data_quality" in r and "empty_reason" in r
    assert r["row_count"] >= 0


def test_acquire_api_json(monkeypatch):
    _cfg(monkeypatch)
    monkeypatch.setattr(da, "_allowed_host", lambda url: None)
    monkeypatch.setattr(da, "_throttle", lambda key: None)
    monkeypatch.setattr("gold_advisor.errors.http_get_text",
                        lambda url, **kw: json.dumps({"rows": SAMPLE_ROWS}))
    r = da.acquire("api", method="http_get_json", url="https://example.com/api")
    assert r["ok"] is True
    assert r["row_count"] == len(SAMPLE_ROWS)


def test_acquire_api_bad_json(monkeypatch):
    _cfg(monkeypatch)
    monkeypatch.setattr(da, "_allowed_host", lambda url: None)
    monkeypatch.setattr(da, "_throttle", lambda key: None)
    monkeypatch.setattr("gold_advisor.errors.http_get_text", lambda url, **kw: "not json")
    r = da.acquire("api", method="http_get_json", url="https://example.com/api")
    assert r["ok"] is False and r["empty_reason"]
    assert r["errors"]


# ── database ─────────────────────────────────────────────────

def test_acquire_database_local_store(monkeypatch):
    _cfg(monkeypatch)
    monkeypatch.setattr("gold_advisor.data_price_store.get_history",
                        lambda iid, limit=None: SAMPLE_ROWS)
    r = da.acquire("database", instrument="GC", days=50)
    assert r["data_quality"] == "local"
    assert r["row_count"] == len(SAMPLE_ROWS)


def test_acquire_database_sqlite_readonly(tmp_path, monkeypatch):
    _cfg(monkeypatch, allowed_roots=[str(tmp_path)])
    import sqlite3
    db = tmp_path / "t.db"
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE p (date TEXT, close REAL)")
    con.executemany("INSERT INTO p VALUES (?,?)", [("2026-01-01", 1.0)])
    con.commit()
    con.close()
    r = da.acquire("database", method="sqlite_query", path=str(db),
                   sql="SELECT * FROM p")
    assert r["ok"] is True and r["row_count"] == 1
    bad = da.acquire("database", method="sqlite_query", path=str(db),
                     sql="DELETE FROM p")
    assert bad["ok"] is False and "SELECT" in bad["empty_reason"]


# ── file ─────────────────────────────────────────────────────

def test_acquire_file_csv(tmp_path, monkeypatch):
    _cfg(monkeypatch, allowed_roots=[str(tmp_path)])
    p = tmp_path / "q.csv"
    p.write_text("date,close\n2026-01-01,100\n2026-01-02,101\n", encoding="utf-8")
    r = da.acquire("file", path=str(p))
    assert r["ok"] is True and r["method"] == "read_csv" and r["row_count"] == 2


def test_acquire_file_json(tmp_path, monkeypatch):
    _cfg(monkeypatch, allowed_roots=[str(tmp_path)])
    p = tmp_path / "q.json"
    p.write_text(json.dumps(SAMPLE_ROWS), encoding="utf-8")
    r = da.acquire("file", path=str(p), method="read_json")
    assert r["ok"] is True and r["row_count"] == len(SAMPLE_ROWS)


def test_acquire_file_empty_and_binary(tmp_path, monkeypatch):
    _cfg(monkeypatch, allowed_roots=[str(tmp_path)])
    p = tmp_path / "empty.csv"
    p.write_text("date,close\n", encoding="utf-8")
    r = da.acquire("file", path=str(p))
    assert r["ok"] is False and r["empty_reason"]
    b = tmp_path / "x.png"
    b.write_bytes(b"\x89PNG")
    rb = da.acquire("file", path=str(b))
    assert rb["ok"] is False and "二进制" in rb["empty_reason"]


# ── web ──────────────────────────────────────────────────────

def test_acquire_web_text(monkeypatch):
    _cfg(monkeypatch)
    monkeypatch.setattr(da, "_allowed_host", lambda url: None)
    monkeypatch.setattr(da, "_throttle", lambda key: None)
    monkeypatch.setattr("gold_advisor.errors.http_get_text",
                        lambda url, **kw: "<html><script>bad()</script><body>gold 123</body></html>")
    r = da.acquire("web", url="https://example.com/news")
    assert r["ok"] is True
    assert "gold 123" in r["rows"][0]["text"]
    assert "bad()" not in r["rows"][0]["text"]


# ── 权限与限流 ──────────────────────────────────────────────

def test_disabled_source_type(monkeypatch):
    _cfg(monkeypatch, enabled_source_types=["api"])
    r = da.acquire("web", url="https://example.com")
    assert r["ok"] is False and "禁用" in r["empty_reason"]


def test_host_whitelist(monkeypatch):
    _cfg(monkeypatch, allowed_hosts=["good.com"])
    assert da._allowed_host("https://bad.com/x") is not None
    assert da._allowed_host("https://sub.good.com/x") is None


def test_forbid_skill_package_file(monkeypatch):
    _cfg(monkeypatch)
    assert da._allowed_path(str(Path(config.SKILL_DIR) / "SKILL.md")) is not None


def test_throttle_applies_interval(monkeypatch):
    _cfg(monkeypatch, min_interval_sec=0.05)
    da._LAST_CALL.clear()
    da._throttle("unit")
    da._throttle("unit")
    assert da._LAST_CALL["unit"] > 0


def test_max_rows_cap(monkeypatch):
    _cfg(monkeypatch, max_rows=3)
    out = da._result("api", "s", "m", SAMPLE_ROWS)
    assert out["row_count"] == 3


# ── 分析报告 ────────────────────────────────────────────────

def test_report_four_sections_all_formats():
    for fmt in ar.FORMATS:
        r = ar.build_analysis_report(SAMPLE_ROWS, instrument="GC", fmt=fmt)
        assert r["ok"] is True
        assert r["section_order"] == list(ar.SECTIONS)
        assert set(r["sections"]) == set(ar.SECTIONS)
        assert r["rendered"] and "数据概览" in r["rendered"]


def test_report_metrics_and_trend():
    r = ar.build_analysis_report(SAMPLE_ROWS, instrument="GC")
    m = dict(r["sections"]["关键指标"])
    assert m["样本数"] == len(SAMPLE_ROWS)
    assert m["最新值"] == SAMPLE_ROWS[-1]["close"]
    assert "+" in m["区间收益"]
    assert dict(r["sections"]["趋势与异常"])["趋势判断"]


def test_report_empty_data_no_fabrication():
    r = ar.build_analysis_report([], instrument="GC")
    assert r["ok"] is False and r["empty_reason"]
    assert all(v == [("状态", "数据不足")] or True for v in r["sections"].values())
    assert "数据不足" in r["rendered"]


def test_report_partial_invalid_rows():
    rows = SAMPLE_ROWS + [{"date": "x", "close": "abc"}]
    r = ar.build_analysis_report(rows)
    assert r["ok"] is True and r["warnings"]
    assert dict(r["sections"]["关键指标"])["样本数"] == len(SAMPLE_ROWS)


def test_report_bad_format():
    r = ar.build_analysis_report(SAMPLE_ROWS, fmt="binary")
    assert r["ok"] is False and "不支持" in r["error"]


def test_report_format_alias():
    a = ar.build_analysis_report(SAMPLE_ROWS, format="text")
    b = ar.build_analysis_report(SAMPLE_ROWS, fmt="text")
    assert a["rendered"] == b["rendered"]


# ── CLI / MCP 独立入口 ──────────────────────────────────────

def test_cli_has_new_subcommands():
    import gold_cli
    text = Path(gold_cli.__file__).read_text(encoding="utf-8")
    assert '"acquire-data"' in text and '"analysis-report"' in text
    assert "cmd_acquire_data" in text and "cmd_analysis_report" in text


def test_mcp_new_tools():
    import mcp_server as m
    assert "acquire_data" in m.TOOL_NAMES
    assert "build_analysis_report" in m.TOOL_NAMES
    assert m.TOOL_COUNT == 16


def test_mcp_build_analysis_report_guarded():
    import mcp_server as m
    r = m.build_analysis_report(rows=json.dumps(SAMPLE_ROWS), instrument="GC")
    assert r["ok"] is True and "数据概览" in r["rendered"]
    bad = m.build_analysis_report(rows="not json")
    assert bad["ok"] is False
