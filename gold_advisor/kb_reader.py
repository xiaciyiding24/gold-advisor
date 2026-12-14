#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库读回（kb_reader.py）：从已同步目标读回历史预测/检索。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import List, Optional

from gold_advisor import kb_http
from gold_advisor import kb_render
from gold_advisor.kb_sync import get_target


def _resolve_path(raw, default: Path) -> Path:
    """目标路径绝对化。

    相对路径按进程 CWD 解析——MCP Server 的 CWD 由宿主决定，写出/读回
    落点不可控。统一 expanduser().resolve() 固定成绝对路径
    （strict=False，对不存在的路径同样可用）。
    """
    return Path(raw or default).expanduser().resolve()


def _md_files(target: dict) -> List[Path]:
    base = _resolve_path(target.get("path"),
                         Path.home() / ".gold-advisor" / "kb")
    if not base.is_dir():
        return []
    try:
        candidates = list(base.glob("*.md"))
    except OSError:
        return []
    out = []
    for p in candidates:
        try:
            mtime = p.stat().st_mtime
        except OSError:
            continue  # 文件刚被删/无权限 → 跳过，不让整个读取失败
        out.append((mtime, p))
    out.sort(key=lambda t: t[0], reverse=True)
    return [p for _, p in out]


def read_latest(iid: str, target_name: str) -> Optional[dict]:
    """读回某标的最近一次同步的预测（markdown/obsidian 目标）。"""
    tgt = get_target(target_name)
    if not tgt or tgt.get("type") not in ("markdown", "obsidian"):
        return None
    for p in _md_files(tgt):
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        data = kb_render.parse_machine_line(text)
        if data and str(data.get("iid", "")).upper() == iid.upper():
            return {"file": str(p), "forecast": data}
    return None


def read_history(iid: str, target_name: str, limit: int = 10) -> List[dict]:
    """读回某标的全部历史预测（新→旧）。"""
    tgt = get_target(target_name)
    if not tgt:
        return []
    out = []
    if tgt.get("type") in ("markdown", "obsidian"):
        for p in _md_files(tgt):
            try:
                text = p.read_text(encoding="utf-8")
            except OSError:
                continue
            data = kb_render.parse_machine_line(text)
            if data and str(data.get("iid", "")).upper() == iid.upper():
                out.append({"file": str(p), "forecast": data})
                if len(out) >= limit:
                    break
    elif tgt.get("type") == "sqlite":
        p = _resolve_path(tgt.get("path"),
                          Path.home() / ".gold-advisor" / "kb" / "gold_kb.db")
        if not p.exists():
            return []
        try:
            with closing(sqlite3.connect(str(p))) as conn:
                rows = conn.execute(
                    "SELECT payload FROM kb_forecasts WHERE iid=? "
                    "ORDER BY updated_at DESC LIMIT ?", (iid, int(limit))
                ).fetchall()
        except sqlite3.Error:
            return []  # 表不存在（旧库）等 → 无历史，不抛异常
        for (payload,) in rows:
            try:
                out.append({"forecast": json.loads(payload)})
            except ValueError:
                continue
    return out


def search_markdown(query: str, target_name: str,
                    limit: int = 20) -> List[dict]:
    """本地 markdown/obsidian 全文检索。"""
    tgt = get_target(target_name)
    if not tgt:
        return []
    hits = []
    q = query.lower()
    for p in _md_files(tgt):
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if q in text.lower():
            i = text.lower().index(q)
            hits.append({"file": str(p), "title": p.stem,
                         "snippet": text[max(0, i - 40):i + 80]})
            if len(hits) >= limit:
                break
    return hits


def dify_retrieve(query: str, target_name: str, top_k: int = 5) -> List[dict]:
    """dify 知识库检索（读回通道）。"""
    tgt = get_target(target_name)
    if not tgt:
        return []
    opts = tgt.get("options") or {}
    api_key = opts.get("api_key") or __import__("os").environ.get(
        "DIFY_API_KEY", "")
    base = opts.get("url") or __import__("os").environ.get(
        "DIFY_URL", "https://api.dify.ai/v1")
    dataset = opts.get("dataset") or __import__("os").environ.get(
        "DIFY_DATASET", "")
    if not (api_key and dataset):
        raise RuntimeError("dify 凭证缺失（DIFY_API_KEY / dataset）")
    resp = kb_http.post_json(
        f"{base}/datasets/{dataset}/retrieve",
        {"query": query, "retrieval_model": {"top_k": int(top_k)}},
        headers={"Authorization": f"Bearer {api_key}"})
    out = []
    for r in resp.get("records") or []:
        seg = r.get("segment") or {}
        out.append({"content": seg.get("content", ""),
                    "score": r.get("score")})
    return out


def ima_search(keyword: str, target_name: str, limit: int = 20) -> List[dict]:
    """ima 检索（聚合容错——搜索接口不稳定，历史坑）。"""
    from gold_advisor import kb_ima_client as ima_client
    tgt = get_target(target_name) or {}
    opts = tgt.get("options") or {}
    return ima_client.search_notes(keyword, limit=limit,
                                   token=opts.get("token"))


def compare_with_history(fc: dict, target_name: str,
                         limit: int = 5) -> dict:
    """当前预测 vs 知识库历史预测（方向/预期变化对比）。"""
    iid = fc.get("iid", "")
    history = read_history(iid, target_name, limit=limit)
    cur = kb_render.parse_machine_line(kb_render.machine_line(fc)) or {}
    rows = []
    for h in history:
        old = h.get("forecast") or {}
        rows.append({
            "as_of": old.get("as_of"),
            "signal": old.get("signal"),
            "spot": old.get("spot"),
            "spot_chg_since_pct": (round((fc.get("spot", 0)
                                          / old.get("spot") - 1) * 100, 2)
                                   if old.get("spot")
                                   and fc.get("spot") else None),
        })
    return {"iid": iid, "current": {"as_of": cur.get("as_of"),
                                    "signal": cur.get("signal")},
            "history": rows, "n": len(rows)}
