#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库适配器（kb_adapters.py）

统一入口: sync_target(target, bundle) -> str（远端标识/文件路径）
目标类型: TARGET_TYPES（本地文件/库） + NET_TYPES（联网服务，凭证走环境变量）
失败由 kb_sync.run_sync 逐目标隔离——适配器只管抛异常。
"""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional

from gold_advisor import kb_ima_client as ima_client
from gold_advisor import kb_render

TARGET_TYPES = ["markdown", "obsidian", "sqlite", "json", "csv",
                "ima", "dify", "notion", "yuque", "siyuan", "flomo"]
NET_TYPES = ("ima", "dify", "notion", "yuque", "siyuan", "flomo")


def _resolve_path(raw, default: Path) -> Path:
    """目标路径绝对化。

    相对路径按进程 CWD 解析——CLI 下尚可预期，但 MCP Server 的 CWD 由宿主
    决定，写出的 .md 会落在不可预期位置。统一 expanduser().resolve()
    固定成绝对路径（strict=False，对不存在的路径同样可用）。
    """
    return Path(raw or default).expanduser().resolve()


def sync_target(target: dict, bundle: dict) -> str:
    """分发到具体适配器（签名统一，供 kb_sync 注册表调用）。"""
    ttype = str(target.get("type", "")).lower()
    fn = globals().get(f"sync_{ttype}")
    if fn is None:
        raise ValueError(f"未知知识库类型: {ttype}（可选 {TARGET_TYPES}）")
    return fn(target, bundle)


# ── 本地类 ──

def _out_path(target: dict, bundle: dict, suffix: str) -> Path:
    base = _resolve_path(target.get("path"),
                         Path.home() / ".gold-advisor" / "kb")
    base.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in bundle.get("title", "bundle")
                   if c.isalnum() or c in "_-（）()")
    return base / f"{safe}.{suffix}"


def sync_markdown(target: dict, bundle: dict) -> str:
    p = _out_path(target, bundle, "md")
    p.write_text(bundle.get("markdown", ""), encoding="utf-8")
    return str(p)


def sync_obsidian(target: dict, bundle: dict) -> str:
    """Obsidian：frontmatter（空值键必须写 []，历史坑）+ MOC 双链索引。"""
    p = _out_path(target, bundle, "md")
    fc = bundle.get("forecast") or {}
    fm = [
        "---",
        f"title: {bundle.get('title', '')}",
        f"iid: {fc.get('iid', '')}",
        f"as_of: {fc.get('as_of', '')}",
        f"tags: [gold, 黄金分析, gold-advisor]",
        f"horizons: []",
        f"direction: {bundle.get('direction', 'neutral')}",
        "---",
        "",
        bundle.get("markdown", ""),
        "",
        "相关: [[黄金MOC]] ｜ [[黄金因子手册]]",
    ]
    p.write_text("\n".join(fm), encoding="utf-8")
    # MOC 索引（双链）
    moc = _resolve_path(target.get("path"),
                        Path.home() / ".gold-advisor" / "kb") / "黄金MOC.md"
    link = f"- [[{p.stem}]]\n"
    if moc.exists():
        text = moc.read_text(encoding="utf-8")
        if p.stem not in text:
            moc.write_text(text.rstrip("\n") + "\n" + link,
                           encoding="utf-8")
    else:
        moc.write_text("# 黄金分析 MOC\n\n" + link, encoding="utf-8")
    return str(p)


def sync_json(target: dict, bundle: dict) -> str:
    p = _out_path(target, bundle, "json")
    p.write_text(json.dumps({"forecast": bundle.get("forecast"),
                             "machine": bundle.get("machine")},
                            ensure_ascii=False, indent=1, default=str),
                 encoding="utf-8")
    return str(p)


def sync_csv(target: dict, bundle: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    fc = bundle.get("forecast") or {}
    w.writerow(["horizon", "direction", "prob_up", "expected_ret_pct",
                "p10_pct", "p90_pct"])
    for h, hd in (fc.get("horizons") or {}).items():
        w.writerow([h, hd.get("direction"), hd.get("prob_up"),
                    hd.get("expected_ret_pct"), hd.get("p10_pct"),
                    hd.get("p90_pct")])
    p = _out_path(target, bundle, "csv")
    p.write_text(buf.getvalue(), encoding="utf-8")
    return str(p)


def sync_sqlite(target: dict, bundle: dict) -> str:
    p = _resolve_path(target.get("path"),
                      Path.home() / ".gold-advisor" / "kb" / "gold_kb.db")
    p.parent.mkdir(parents=True, exist_ok=True)
    fc = bundle.get("forecast") or {}
    with closing(sqlite3.connect(str(p))) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS kb_forecasts("
            "bundle_key TEXT PRIMARY KEY, iid TEXT, as_of TEXT, "
            "payload TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        conn.execute(
            "INSERT OR REPLACE INTO kb_forecasts(bundle_key, iid, as_of, "
            "payload) VALUES(?,?,?,?)",
            (bundle.get("bundle_key", ""), fc.get("iid"), fc.get("as_of"),
             json.dumps(fc, ensure_ascii=False, default=str)))
        conn.commit()  # closing() 不自动提交
    return str(p)


# ── 联网类 ──

def sync_ima(target: dict, bundle: dict) -> str:
    """ima 三态幂等（无更新接口）：跳过/追加更新段/新建——由 kb_sync
    依据状态 hash 调度；本函数只负责新建与追加两种写。"""
    opts = target.get("options") or {}
    mode = bundle.get("ima_mode", "create")  # create / append
    if mode == "append":
        content = (bundle.get("markdown", "")
                   + "\n\n## 更新段\n"
                   + bundle.get("append_text", ""))
    else:
        content = bundle.get("markdown", "")
    resp = ima_client.write_note(bundle.get("title", "黄金分析"), content,
                                 lib_id=str(opts.get("lib", "")),
                                 token=opts.get("token"))
    return ",".join(resp.get("note_ids") or [])


def sync_dify(target: dict, bundle: dict) -> str:
    opts = target.get("options") or {}
    api_key = opts.get("api_key") or os.environ.get("DIFY_API_KEY", "")
    base = opts.get("url") or os.environ.get("DIFY_URL",
                                             "https://api.dify.ai/v1")
    if not api_key:
        raise RuntimeError("dify 凭证缺失: 设 DIFY_API_KEY")
    dataset = opts.get("dataset") or os.environ.get("DIFY_DATASET", "")
    if not dataset:
        raise RuntimeError("dify 缺 dataset id")
    from gold_advisor import kb_http
    body = {"name": bundle.get("title", ""), "text": bundle.get("markdown", ""),
            "indexing_technique": "high_quality",
            "process_rule": {"mode": "automatic"}}
    resp = kb_http.post_json(
        f"{base}/datasets/{dataset}/document/create-by-text", body,
        headers={"Authorization": f"Bearer {api_key}"})
    doc = (resp.get("document") or {})
    return str(doc.get("id", resp.get("task_id", "submitted")))


def _generic_post(target: dict, bundle: dict, env_key: str, url: str,
                  body_fn) -> str:
    opts = target.get("options") or {}
    token = opts.get("token") or os.environ.get(env_key, "")
    if not token:
        raise RuntimeError(f"凭证缺失: 设 {env_key}")
    from gold_advisor import kb_http
    resp = kb_http.post_json(url, body_fn(bundle, token),
                             headers={"Authorization": f"Bearer {token}"})
    return str(resp.get("id") or resp.get("note_id")
               or resp.get("data", {}).get("id", "submitted"))


def sync_notion(target: dict, bundle: dict) -> str:
    return _generic_post(
        target, bundle, "NOTION_TOKEN",
        (target.get("options") or {}).get(
            "url", "https://api.notion.com/v1/pages"),
        lambda b, t: {
            "parent": {"database_id": (target.get("options") or {})
                       .get("database", "")},
            "properties": {"title": {"title": [
                {"text": {"content": b.get("title", "")}}]}},
            "children": [{"object": "block", "type": "paragraph",
                          "paragraph": {"rich_text": [
                              {"type": "text",
                               "text": {"content": b.get("markdown", "")
                                        [:2000]}}]}}]})


def sync_yuque(target: dict, bundle: dict) -> str:
    repo = (target.get("options") or {}).get("repo", "")
    return _generic_post(
        target, bundle, "YUQUE_TOKEN",
        f"https://www.yuque.com/api/v2/repos/{repo}/docs",
        lambda b, t: {"title": b.get("title", ""),
                      "slug": b.get("bundle_key", ""),
                      "format": "markdown",
                      "body": b.get("markdown", "")})


def sync_siyuan(target: dict, bundle: dict) -> str:
    url = (target.get("options") or {}).get(
        "url", "http://127.0.0.1:6806/api/block/insertBlock")
    return _generic_post(
        target, bundle, "SIYUAN_TOKEN", url,
        lambda b, t: {"dataType": "markdown",
                      "data": b.get("markdown", ""),
                      "parentID": (target.get("options") or {})
                      .get("parent_id", "")})


def sync_flomo(target: dict, bundle: dict) -> str:
    content = f"#{bundle.get('tags', '#黄金')} {bundle.get('markdown', '')[:4000]}"
    opts = target.get("options") or {}
    url = opts.get("url") or os.environ.get("FLOMO_URL", "")
    if not url:
        raise RuntimeError("flomo 凭证缺失: 设 FLOMO_URL（官方 API 地址）")
    from gold_advisor import kb_http
    resp = kb_http.post_json(url, {"content": content[:8000]})
    return str(resp.get("note_id", "submitted"))
