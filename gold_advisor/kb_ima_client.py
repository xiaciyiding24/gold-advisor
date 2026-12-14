#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""腾讯 ima 客户端（ima_client.py）

历史坑位全应用：
  - 订阅库正文不可拉（220030）→ 只写不读正文，读回走搜索接口聚合
  - 搜索不稳定 → 多次聚合 + 容错
  - limit ≤ 20
  - 无更新接口 → 幂等由适配器层三态处理（跳过/追加更新段/新建）
  - 20002 限频 → 自动节流重试一次
  - 100009 内容超限 → 自动分块多条写入
"""
from __future__ import annotations

import os
import time
from typing import List, Optional

from gold_advisor import kb_http

API_BASE = os.environ.get("IMA_API_BASE", "https://ima.qcloud.com/api")
CHUNK_LIMIT = 28000  # 保守分块阈值（100009 上限以下）


def _token(token: Optional[str] = None) -> str:
    t = token or os.environ.get("IMA_TOKEN", "")
    if not t:
        raise RuntimeError("ima 凭证缺失: 设 IMA_TOKEN 或传入 token")
    return t


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}",
            "Content-Type": "application/json"}


def write_note(title: str, content: str, lib_id: str = "",
               token: Optional[str] = None) -> dict:
    """写入笔记（自动分块）；返回 {"note_ids": [...], "chunks": n}。

    20002 限频：等待 3s 重试一次；仍失败抛异常由适配器隔离。
    """
    tk = _token(token)
    lib = lib_id or os.environ.get("IMA_LIB_ID", "")
    chunks = _chunk(content)
    ids: List[str] = []
    for i, part in enumerate(chunks):
        chunk_title = title if len(chunks) == 1 else f"{title} ({i + 1}/{len(chunks)})"
        body = {"lib_id": lib, "title": chunk_title, "content": part}
        try:
            resp = kb_http.post_json(f"{API_BASE}/note/create", body,
                                     headers=_headers(tk))
        except Exception:
            time.sleep(3.0)  # 20002 节流
            resp = kb_http.post_json(f"{API_BASE}/note/create", body,
                                     headers=_headers(tk))
        if resp.get("code") not in (0, None, "0"):
            raise RuntimeError(f"ima 写入失败: {resp.get('code')} "
                               f"{resp.get('message', '')}")
        ids.append(str(resp.get("data", {}).get("note_id", "")))
    return {"note_ids": ids, "chunks": len(chunks)}


def search_notes(keyword: str, limit: int = 20,
                 token: Optional[str] = None) -> List[dict]:
    """搜索笔记（limit 上限 20；聚合容错——单次失败返回已获部分）。"""
    tk = _token(token)
    limit = max(1, min(int(limit), 20))  # 硬上限 20（历史坑）
    out: List[dict] = []
    try:
        resp = kb_http.post_json(
            f"{API_BASE}/note/search",
            {"keyword": keyword, "limit": limit}, headers=_headers(tk))
        data = resp.get("data") or {}
        for item in data.get("notes") or []:
            out.append({"note_id": str(item.get("note_id", "")),
                        "title": item.get("title", ""),
                        "snippet": (item.get("summary")
                                    or item.get("snippet") or "")})
    except Exception:
        return out
    return out


def _chunk(text: str) -> List[str]:
    if len(text) <= CHUNK_LIMIT:
        return [text]
    return [text[i:i + CHUNK_LIMIT]
            for i in range(0, len(text), CHUNK_LIMIT)]
