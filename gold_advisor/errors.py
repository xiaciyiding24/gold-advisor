#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网络与数值容错工具（errors.py）

所有外部 HTTP 出网共用这里的小工具；测试可整体 mock。
"""


def create_ssl_context():
    """默认 SSL 上下文（放宽安全级别，兼容部分老站点如 SPDR/FRED）。"""
    import ssl

    ctx = ssl.create_default_context()
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    except Exception:
        pass
    return ctx


def make_headers(referer: str = "https://quote.eastmoney.com/") -> dict:
    """构造浏览器风格请求头（部分接口校验 UA/Referer）。"""
    return {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/126.0.0.0 Safari/537.36"),
        "Referer": referer,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }


def safe_float(v, default=0.0) -> float:
    """宽松 float 转换（'-' / None / 空串 → default），东财字段常见脏值。"""
    try:
        if v is None or v == "-" or v == "":
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def http_get_text(url: str, referer: str = "", timeout: int = 15,
                  retries: int = 2) -> str:
    """通用 GET 文本（指数退避），失败抛最后异常，由调用方兜底。

    GOLD_ADVISOR_OFFLINE=1 时立即快速失败（不等待网络超时，
    供离线测试与断网环境使用）。
    """
    import os
    import time
    import urllib.request

    if os.environ.get("GOLD_ADVISOR_OFFLINE") == "1":
        raise IOError("offline mode (GOLD_ADVISOR_OFFLINE=1)")

    headers = make_headers(referer or "https://www.google.com/")
    last_exc = None
    for attempt in range(max(1, retries)):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=create_ssl_context()) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            last_exc = e
            if attempt < retries - 1:
                time.sleep(min(2.0 ** attempt, 5.0))
    raise last_exc  # type: ignore[misc]
