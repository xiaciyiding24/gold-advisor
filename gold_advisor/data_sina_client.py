#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新浪 / 腾讯 / gold-api 实时报价客户端（data_sina_client.py）

背景（2026-10-20 实测）：东财 push2 与 yfinance 会被 IP 级限流/封禁，
导致伦敦金（XAU）等无东财 secid 的标的整条链失守、掉进 sample mock。
新浪外盘期货接口 hq.sinajs.cn 在同样网络下仍稳定返回真实报价，
腾讯 qt.gtimg.cn 与 gold-api.com 作为二级/三级备援。

只提供**实时报价**，不提供日K历史——新浪/腾讯的历史接口（jsonp
InnerFuturesNewService / appstock fqkline）均已改版失效。

字段位（sina hf_ 与 tencent hf_ 实测一致，已用最高/最低/昨收/开盘
四项交叉校验）：
    0 当前价 | 4 最高 | 5 最低 | 6 时间 | 7 昨收 | 8 开盘
    12 日期 | 13 品种名称
"""
from __future__ import annotations

import json
import os
import re
from typing import Optional

from gold_advisor.errors import make_headers, safe_float

SINA_URL = "https://hq.sinajs.cn/list={symbol}"
TENCENT_URL = "https://qt.gtimg.cn/q={symbol}"
GOLDAPI_URL = "https://api.gold-api.com/price/{symbol}"

# 各后端的行情源标识（写进 source 字段，供人工追溯）
SINA_NAME = "sina"
TENCENT_NAME = "tencent"
GOLDAPI_NAME = "goldapi"

_MIN_INTERVAL = 0.4  # 轻量节流，避免被新浪风控
_last_request_ts = 0.0


def _throttle() -> None:
    global _last_request_ts
    import time
    now = time.time()
    wait = _last_request_ts + _MIN_INTERVAL - now
    if wait > 0:
        time.sleep(wait)
    _last_request_ts = time.time()


def _get_gbk_text(url: str, referer: str) -> str:
    """取 GBK 文本（新浪/腾讯行情均为 GBK 编码，utf-8 解码会乱码）。"""
    import urllib.request
    headers = make_headers(referer)
    headers["Accept"] = "*/*"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as r:
        raw = r.read()
    for enc in ("gbk", "gb18030", "utf-8"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _offline() -> bool:
    return os.environ.get("GOLD_ADVISOR_OFFLINE") == "1"


def _parse_hf_fields(text: str, symbol: str) -> Optional[dict]:
    """解析 sina/tencent 的 hf_ 行情串。

    形如：
        var hq_str_hf_XAU="4134.52,...,2026-10-20,伦敦金（现货黄金）";
        v_hf_XAU="4134.21,...,2026-10-20,伦敦金（现货黄金）";
    """
    if not text:
        return None
    m = re.search(r'"([^"]*)"', text)
    if not m:
        return None
    parts = [p.strip() for p in m.group(1).split(",")]
    if len(parts) < 9:
        return None

    def at(i: int) -> float:
        return safe_float(parts[i]) if i < len(parts) else 0.0

    price = at(0)
    if price <= 0:
        return None
    prev_close = at(7)
    out = {
        "name": parts[13] if len(parts) > 13 else symbol,
        "code": symbol,
        "price": price,
        "prev_close": prev_close or price,
        "open": at(8),
        "high": at(4),
        "low": at(5),
        "vol": 0.0,
        "chg_pct": 0.0,
        "date": parts[12] if len(parts) > 12 else "",
        "time": parts[6] if len(parts) > 6 else "",
    }
    if prev_close > 0:
        out["chg_pct"] = round(price / prev_close - 1.0, 6)
    return out


def fetch_sina_quote(symbol: str) -> dict:
    """新浪外盘期货报价（hf_XAU 伦敦金现货 / hf_GC 纽约黄金 / hf_SI 白银）。

    失败返回 {}（由调用方降级链接管）。
    """
    if _offline():
        return {}
    try:
        _throttle()
        text = _get_gbk_text(SINA_URL.format(symbol=symbol),
                             "https://finance.sina.com.cn")
    except Exception:  # noqa: BLE001 绝不拖垮主流程
        return {}
    q = _parse_hf_fields(text, symbol)
    if q:
        q["source"] = f"{SINA_NAME}:{symbol}"
    return q or {}


def fetch_tencent_quote(symbol: str) -> dict:
    """腾讯外盘期货报价（新浪的二级备援）。失败返回 {}。"""
    if _offline():
        return {}
    try:
        _throttle()
        text = _get_gbk_text(TENCENT_URL.format(symbol=symbol),
                             "https://gu.qq.com/")
    except Exception:  # noqa: BLE001
        return {}
    q = _parse_hf_fields(text, symbol)
    if q:
        q["source"] = f"{TENCENT_NAME}:{symbol}"
    return q or {}


def fetch_goldapi_quote(symbol: str) -> dict:
    """gold-api.com 现货报价（XAU/XAG），三级备援。失败返回 {}。"""
    if _offline():
        return {}
    try:
        _throttle()
        import urllib.request
        req = urllib.request.Request(GOLDAPI_URL.format(symbol=symbol),
                                     headers=make_headers(
                                         "https://www.gold-api.com/"))
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001
        return {}
    price = safe_float(data.get("price"))
    if price <= 0:
        return {}
    return {
        "name": str(data.get("name") or symbol),
        "code": symbol,
        "price": price,
        "prev_close": 0.0,
        "open": 0.0,
        "high": 0.0,
        "low": 0.0,
        "vol": 0.0,
        "chg_pct": 0.0,
        "date": str(data.get("updatedAt") or "")[:10],
        "time": str(data.get("updatedAt") or "")[11:19],
        "source": f"{GOLDAPI_NAME}:{symbol}",
    }


# 后端名列表（供 data_prices.fetch_quote 降级链调度）。
# 注意：这里存**名字**而不是函数对象——若在 import 时把函数对象捕获进
# 字典，后续的 monkeypatch / 热替换 / 插件化都会失效（函数对象是快照）。
QUOTE_BACKENDS = ("sina", "tencent", "goldapi")


def get_quote_backend(kind: str):
    """按名字取报价函数（调用时才解析 globals，保证可替换）。"""
    fn = globals().get(f"fetch_{kind}_quote")
    return fn if callable(fn) else None
