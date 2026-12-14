#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""东方财富 push2 行情客户端（em_push2.py）

免费无 Key。实测可用 secid（2026-09）:
  COMEX黄金 101.GC00Y / COMEX白银 101.SI00Y / WTI 102.CL00Y
  沪金主连 113.aum / 美元指数 100.DXY / VIX 100.VIX / 标普 100.SPX
  A股ETF 1.518880 / 0.159937 / 0.159934 / 1.159562
  板块 90.BK1047（贵金属行业）
特性: 多主机轮换 + 全局节流(>=1.2s) + 指数退避重试 + f59 小数位还原。
"""
from __future__ import annotations

import json
import time
from typing import List, Optional

from gold_advisor.errors import create_ssl_context, make_headers, safe_float


class EastMoneyClient:
    """东财 push2 统一客户端（行情 + 日K）。"""

    QUOTE_HOSTS = ("push2delay.eastmoney.com", "push2.eastmoney.com")
    KLINE_HOSTS = ("push2his.eastmoney.com",
                   "92.push2his.eastmoney.com",
                   "1.push2his.eastmoney.com")
    MIN_INTERVAL = 1.2
    RETRIES = 3
    QUOTE_FIELDS = "f43,f44,f45,f46,f47,f57,f58,f59,f60,f170"

    _last_request_ts = 0.0  # 类级别节流（所有实例共享）

    def __init__(self, timeout: int = 10):
        self.timeout = timeout
        self._ctx = create_ssl_context()
        self._host_idx = 0

    # ── 内部工具 ──
    def _throttle(self) -> None:
        now = time.time()
        wait = EastMoneyClient._last_request_ts + self.MIN_INTERVAL - now
        if wait > 0:
            time.sleep(wait)
        EastMoneyClient._last_request_ts = time.time()

    def _next_host(self) -> str:
        host = self.QUOTE_HOSTS[self._host_idx % len(self.QUOTE_HOSTS)]
        self._host_idx += 1
        return host

    def _get_json(self, url: str, retries: Optional[int] = None) -> dict:
        """带节流+重试的 GET JSON；全部失败返回 {"_error": ...}，不抛异常。"""
        if retries is None:
            retries = self.RETRIES
        last_err = None
        for attempt in range(max(1, retries)):
            self._throttle()
            try:
                import urllib.request
                req = urllib.request.Request(url, headers=make_headers())
                with urllib.request.urlopen(req, timeout=self.timeout,
                                            context=self._ctx) as r:
                    return json.loads(r.read().decode("utf-8",
                                                      errors="replace"))
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < retries - 1:
                    time.sleep(min(2.0 ** attempt, 4.0))
        return {"_error": str(last_err)}

    # ── 实时行情 ──
    def get_quote(self, secid: str) -> dict:
        """实时行情（自动按 f59 小数位还原真实价格）；失败返回 {}。"""
        url = (f"https://{self._next_host()}/api/qt/stock/get"
               f"?secid={secid}&fields={self.QUOTE_FIELDS}")
        data = self._get_json(url).get("data")
        if not data or data.get("f43") in (None, "-"):
            return {}
        try:
            scale = 10 ** int(data.get("f59", 2))
        except (TypeError, ValueError):
            scale = 100

        def scaled(key):
            v = data.get(key)
            return safe_float(v) / scale if v not in (None, "-") else 0.0

        return {
            "name": data.get("f58", "") or "",
            "code": data.get("f57", "") or secid,
            "price": scaled("f43"),
            "high": scaled("f44"),
            "low": scaled("f45"),
            "open": scaled("f46"),
            "prev_close": scaled("f60"),
            "vol": safe_float(data.get("f47")),
            "chg_pct": safe_float(data.get("f170")) / 100.0,
        }

    # ── 日K历史 ──
    def get_klines(self, secid: str, days: int = 250) -> List[dict]:
        """日K历史（前复权，多主机轮换）；失败返回 []。"""
        data = None
        for host in self.KLINE_HOSTS:
            url = (f"https://{host}/api/qt/stock/kline/get"
                   f"?secid={secid}&fields1=f1,f2,f3"
                   f"&fields2=f51,f52,f53,f54,f55,f56"
                   f"&klt=101&fqt=1&end=20500101&lmt={int(days)}")
            # 每主机只试 1 次：被封 IP 时不要火上浇油
            data = self._get_json(url, retries=1).get("data")
            if data and data.get("klines"):
                break
        rows: List[dict] = []
        for line in (data or {}).get("klines") or []:
            parts = str(line).split(",")
            # f51日期 f52开 f53收 f54高 f55低 f56量
            if len(parts) < 6:
                continue
            rows.append({
                "date": parts[0],
                "open": safe_float(parts[1]),
                "close": safe_float(parts[2]),
                "high": safe_float(parts[3]),
                "low": safe_float(parts[4]),
                "vol": safe_float(parts[5]),
            })
        return rows


_CLIENT: Optional[EastMoneyClient] = None


def get_client() -> EastMoneyClient:
    """模块级共享客户端（复用节流）。"""
    global _CLIENT
    if _CLIENT is None:
        from gold_advisor.config import net_config
        _CLIENT = EastMoneyClient(timeout=net_config()["timeout"])
    return _CLIENT


def fetch_em_klines(secid: str, days: int = 250) -> List[dict]:
    """东财日K（模块级便捷入口）。"""
    try:
        return get_client().get_klines(secid, days=days)
    except Exception:
        return []


def fetch_em_quote(secid: str) -> dict:
    """东财实时行情（模块级便捷入口）。"""
    try:
        return get_client().get_quote(secid)
    except Exception:
        return {}
