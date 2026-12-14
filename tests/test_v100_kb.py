#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 知识库层测试：适配器/幂等/失败隔离/读回/CLI。"""
import json
import sqlite3
from pathlib import Path

import pytest

import gold_cli
import kb_cli
from gold_advisor import kb_ima_client as ima_client
from gold_advisor import kb_adapters
from gold_advisor import kb_reader
from gold_advisor import kb_render
from gold_advisor import kb_sync


def _fc():
    from gold_advisor import models_ensemble as ensemble
    return ensemble.run_forecast("GC", mc_paths=50)


def _bundle():
    return kb_sync.build_bundle(_fc())


# ── 渲染 ──

def test_machine_line_roundtrip():
    fc = _fc()
    line = kb_render.machine_line(fc)
    assert line.startswith("<!-- gold-forecast: ")
    data = kb_render.parse_machine_line(line)
    assert data["iid"] == "GC"
    assert "1w" in data["horizons"]
    assert kb_render.parse_machine_line("没有标记") is None


def test_summary_markdown_contains_forecast_table():
    md = kb_render.summary_markdown(_fc())
    assert "黄金分析：COMEX黄金期货" in md
    assert "| 未来1周" in md and "| 未来1年" in md
    assert "非投资建议" in md
    assert md.strip().endswith("-->") or "gold-forecast" in md


# ── 目标注册表 ──

def test_add_list_remove_target():
    kb_sync.add_target("ob", "obsidian", path="Z:/vault/gold")
    kb_sync.add_target("f1", "markdown")
    names = {t["name"] for t in kb_sync.list_targets()}
    assert {"ob", "f1"} <= names
    assert kb_sync.get_target("ob")["path"] == "Z:/vault/gold"
    assert kb_sync.remove_target("ob") is True
    assert kb_sync.remove_target("ob") is False
    with pytest.raises(ValueError):
        kb_sync.add_target("bad", "not_a_type")


# ── 本地适配器 ──

def test_sync_markdown_and_json_csv(tmp_path):
    bundle = _bundle()
    t1 = kb_sync.add_target("m1", "markdown", path=str(tmp_path / "m"))
    t2 = kb_sync.add_target("j1", "json", path=str(tmp_path / "j"))
    t3 = kb_sync.add_target("c1", "csv", path=str(tmp_path / "c"))
    p_md = kb_adapters.sync_target(t1, bundle)
    p_js = kb_adapters.sync_target(t2, bundle)
    p_csv = kb_adapters.sync_target(t3, bundle)
    md = open(p_md, encoding="utf-8").read()
    assert "黄金分析：COMEX黄金期货" in md and "gold-forecast" in md
    data = json.loads(open(p_js, encoding="utf-8").read())
    assert data["forecast"]["iid"] == "GC"
    csv_text = open(p_csv, encoding="utf-8").read()
    assert "horizon,direction" in csv_text


def test_sync_obsidian_frontmatter_and_moc(tmp_path):
    t = kb_sync.add_target("ob", "obsidian", path=str(tmp_path / "vault"))
    p = kb_adapters.sync_target(t, _bundle())
    text = open(p, encoding="utf-8").read()
    # 空值键必须写 []（历史坑）
    assert "horizons: []" in text
    assert text.startswith("---\n")
    assert "[[黄金MOC]]" in text
    moc = tmp_path / "vault" / "黄金MOC.md"
    assert moc.exists()
    assert Path(p).stem in moc.read_text(encoding="utf-8")


def test_sync_sqlite_upsert(tmp_path):
    t = kb_sync.add_target("s1", "sqlite",
                           path=str(tmp_path / "kb.db"))
    bundle = _bundle()
    kb_adapters.sync_target(t, bundle)
    kb_adapters.sync_target(t, bundle)  # 幂等键 INSERT OR REPLACE
    with sqlite3.connect(str(tmp_path / "kb.db")) as conn:
        n, = conn.execute("SELECT COUNT(*) FROM kb_forecasts").fetchone()
    assert n == 1


# ── 同步状态机：幂等 + 失败隔离 ──

def test_run_sync_local_targets_and_idempotent_skip(tmp_path):
    kb_sync.add_target("m1", "markdown", path=str(tmp_path / "m"))
    kb_sync.add_target("j1", "json", path=str(tmp_path / "j"))
    bundle = _bundle()
    ok, fail, details = kb_sync.run_sync(bundle)
    assert not fail and len(ok) == 2
    actions = {d["target"]: d["action"] for d in details}
    assert "skipped" not in actions.values()
    # 再同步：内容未变 → 全部 skipped
    ok2, fail2, det2 = kb_sync.run_sync(bundle)
    assert all(d["action"] == "skipped" for d in det2)
    # force → 重写
    ok3, _, det3 = kb_sync.run_sync(bundle, force=True)
    assert all(d["action"] != "skipped" for d in det3)


def test_run_sync_failure_isolation(tmp_path):
    kb_sync.add_target("good", "markdown", path=str(tmp_path / "g"))
    kb_sync.add_target("bad", "flomo")  # 无凭证 → 必失败
    ok, fail, details = kb_sync.run_sync(_bundle())
    assert "good" in ok and "bad" in fail
    err = next(d for d in details if d["target"] == "bad")
    assert "凭证缺失" in err["error"]


def test_run_sync_unregistered_target():
    ok, fail, details = kb_sync.run_sync(_bundle(), target_names=["nope"])
    assert fail == ["nope"] and "未登记" in details[0]["error"]


# ── ima 三态 ──

def test_ima_three_state_lifecycle(monkeypatch, tmp_path):
    calls = []

    def fake_write_note(title, content, lib_id="", token=None):
        calls.append({"title": title, "content": content,
                      "mode": "append" if "更新段" in content else "create"})
        return {"note_ids": [f"note-{len(calls)}"], "chunks": 1}

    monkeypatch.setattr(ima_client, "write_note", fake_write_note)
    monkeypatch.setattr(kb_adapters.ima_client, "write_note",
                        fake_write_note)
    t = kb_sync.add_target("ima1", "ima", options={"lib": "L1"})
    bundle = _bundle()
    ok1, _, d1 = kb_sync.run_sync(bundle, target_names=["ima1"])
    assert ok1 == ["ima1"] and d1[0]["action"] == "write"
    assert calls[-1]["mode"] == "create"
    # 内容变化 → ima 走追加更新段
    bundle2 = dict(bundle)
    bundle2["markdown"] = bundle["markdown"] + "\n追加内容"
    from gold_advisor.kb_sync import _content_hash
    bundle2["content_hash"] = _content_hash(bundle2)
    ok2, _, d2 = kb_sync.run_sync(bundle2, target_names=["ima1"])
    assert ok2 == ["ima1"]
    assert calls[-1]["mode"] == "append"
    assert "更新段" in calls[-1]["content"]
    # 内容未变 → 跳过（不再调用 ima）
    n_before = len(calls)
    ok3, _, d3 = kb_sync.run_sync(bundle2, target_names=["ima1"])
    assert d3[0]["action"] == "skipped" and len(calls) == n_before


def test_ima_chunking(monkeypatch):
    sent = []

    def fake_post(url, body, headers=None, timeout=20, retries=2):
        sent.append(body)
        return {"code": 0, "data": {"note_id": "n1"}}

    monkeypatch.setattr(ima_client.kb_http, "post_json", fake_post)
    monkeypatch.setenv("IMA_TOKEN", "tk")
    big = "x" * (ima_client.CHUNK_LIMIT * 2 + 100)
    out = ima_client.write_note("长文", big, lib_id="L1")
    assert out["chunks"] == 3
    assert len(sent) == 3
    assert "(3/3)" in sent[-1]["title"]


def test_ima_search_limit_clamp(monkeypatch):
    sent = {}

    def fake_post(url, body, headers=None, timeout=20, retries=2):
        sent.update(body)
        return {"data": {"notes": [{"note_id": "1", "title": "t",
                                    "summary": "s"}]}}

    monkeypatch.setattr(ima_client.kb_http, "post_json", fake_post)
    monkeypatch.setenv("IMA_TOKEN", "tk")
    out = ima_client.search_notes("金价", limit=99)
    assert sent["limit"] == 20  # 硬上限
    assert out[0]["note_id"] == "1"


def test_ima_missing_token_raises():
    import os
    os.environ.pop("IMA_TOKEN", None)
    with pytest.raises(RuntimeError):
        ima_client.write_note("t", "c")


# ── dify ──

def test_dify_sync_and_retrieve(monkeypatch, tmp_path):
    import gold_advisor.kb_http as kb_http
    sent = []

    def fake_post(url, body, headers=None, timeout=20, retries=2):
        sent.append({"url": url, "body": body})
        if "retrieve" in url:
            return {"records": [{"segment": {"content": "实际利率下行"},
                                 "score": 0.9}]}
        return {"document": {"id": "doc-1"}}

    monkeypatch.setattr(kb_http, "post_json", fake_post)
    t = kb_sync.add_target("d1", "dify",
                           options={"api_key": "k", "dataset": "ds"})
    remote = kb_adapters.sync_target(t, _bundle())
    assert remote == "doc-1"
    assert sent[0]["url"].endswith("/document/create-by-text")
    hits = kb_reader.dify_retrieve("实际利率", "d1")
    assert hits and hits[0]["score"] == 0.9


def test_dify_missing_creds(tmp_path):
    t = kb_sync.add_target("d2", "dify", options={})
    with pytest.raises(RuntimeError):
        kb_adapters.sync_target(t, _bundle())


# ── 读回 ──

def test_read_history_and_search(tmp_path):
    kb_sync.add_target("ob", "obsidian", path=str(tmp_path))
    bundle = _bundle()
    kb_sync.run_sync(bundle, target_names=["ob"])
    hist = kb_reader.read_history("GC", "ob")
    assert hist and hist[0]["forecast"]["iid"] == "GC"
    assert kb_reader.read_history("XAU", "ob") == []
    hits = kb_reader.search_markdown("黄金分析", "ob")
    assert hits


def test_compare_with_history(tmp_path):
    kb_sync.add_target("ob2", "obsidian", path=str(tmp_path))
    kb_sync.run_sync(_bundle(), target_names=["ob2"])
    out = kb_reader.compare_with_history(_fc(), "ob2")
    assert out["n"] >= 1
    assert out["history"][0]["as_of"]


# ── CLI ──

def test_kb_cli_full_flow(capsys, tmp_path):
    kb_cli.main(["add-target", "ob", "--type", "obsidian",
                 "--path", str(tmp_path / "v")])
    out = capsys.readouterr().out
    assert "已登记目标" in out
    kb_cli.main(["list-targets"])
    out = capsys.readouterr().out
    assert "ob" in out and "obsidian" in out
    kb_cli.main(["write", "--iid", "GC", "--target", "ob"])
    out = capsys.readouterr().out
    assert "成功" in out
    kb_cli.main(["write", "--iid", "GC", "--target", "ob"])
    out = capsys.readouterr().out
    assert "内容未变" in out
    kb_cli.main(["read", "--iid", "GC", "--target", "ob"])
    out = capsys.readouterr().out
    assert "GC" in out
    kb_cli.main(["search", "--target", "ob", "黄金"])
    out = capsys.readouterr().out
    assert len(out) > 0
    kb_cli.main(["remove-target", "ob"])
    assert "已移除" in capsys.readouterr().out


def test_gold_cli_kb_pointer(capsys):
    with pytest.raises(SystemExit):
        gold_cli.main(["kb", "list"])
