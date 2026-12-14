#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库出网唯一通道（kb_http.py）

所有联网知识库（ima/dify/notion/yuque/siyuan/flomo）的 HTTP 都走这里，
测试统一 monkeypatch 本模块。
"""
from __future__ import annotations

import json
import time
from typing import Optional

from gold_advisor.errors import create_ssl_context, make_headers


def post_json(url: str, body: dict, headers: Optional[dict] = None,
              timeout: int = 20, retries: int = 2) -> dict:
    """POST JSON → 响应 dict；失败抛最后异常（适配器层兜底）。"""
    import urllib.request
    last = None
    for attempt in range(max(1, retries)):
        try:
            h = make_headers()
            h.update(headers or {})
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"), headers=h,
                method="POST")
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=create_ssl_context()) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries - 1:
                time.sleep(min(2.0 ** attempt, 3.0))
    raise last  # type: ignore[misc]


def get_json(url: str, headers: Optional[dict] = None,
             timeout: int = 20, retries: int = 2) -> dict:
    """GET JSON → 响应 dict。"""
    import urllib.request
    last = None
    for attempt in range(max(1, retries)):
        try:
            h = make_headers()
            h.update(headers or {})
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=create_ssl_context()) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries - 1:
                time.sleep(min(2.0 ** attempt, 3.0))
    raise last  # type: ignore[misc]
