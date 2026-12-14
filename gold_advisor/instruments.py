#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""标的注册表（instruments.py）

每个标的声明后端降级链（按序尝试，全部失败 → 本地价格库 → sample mock）。
backends 元素:
  {"kind": "em", "symbol": "101.GC00Y"}        东财 push2
  {"kind": "yf", "symbol": "XAUUSD=X"}         yfinance
  {"kind": "ak_sge"}                           akshare 上金所现货历史
  {"kind": "ak_etf", "symbol": "518880"}       akshare ETF 历史（东财源）
category: spot 现货 / futures 期货 / paper 纸黄金 / etf 基金 / index 指数
          / stock_etf 黄金股类 / fx 汇率 / macro 宏观辅助
supporting=True 为因子辅助序列，不进入主报告标的列表。

quote_backends（可选）：**实时报价**专用链，仅在声明时用于 fetch_quote，
未声明则回落到 backends。新浪/腾讯/gold-api 只提供实时报价、无日K历史，
故只能进报价链，不能进历史链：
  {"kind": "sina", "symbol": "hf_XAU"}         新浪外盘期货（伦敦金现货）
  {"kind": "tencent", "symbol": "hf_XAU"}       腾讯外盘期货
  {"kind": "goldapi", "symbol": "XAU"}          gold-api.com 现货价
"""
from __future__ import annotations

from typing import Dict, List, Optional

INSTRUMENTS: Dict[str, dict] = {
    # ── 金价类 ──
    "XAU": {
        "id": "XAU", "name": "伦敦金现货", "en": "XAU/USD Spot",
        "category": "spot", "currency": "USD",
        "backends": [{"kind": "yf", "symbol": "XAUUSD=X"}],
        # 东财无现货 secid、yfinance 常被限流；新浪/腾讯/gold-api 兜底报价
        "quote_backends": [{"kind": "sina", "symbol": "hf_XAU"},
                           {"kind": "tencent", "symbol": "hf_XAU"},
                           {"kind": "goldapi", "symbol": "XAU"},
                           {"kind": "yf", "symbol": "XAUUSD=X"}],
    },
    "GC": {
        "id": "GC", "name": "COMEX黄金期货", "en": "COMEX Gold Futures (GC)",
        "category": "futures", "currency": "USD",
        "backends": [{"kind": "em", "symbol": "101.GC00Y"},
                     {"kind": "yf", "symbol": "GC=F"}],
        "quote_backends": [{"kind": "em", "symbol": "101.GC00Y"},
                           {"kind": "sina", "symbol": "hf_GC"},
                           {"kind": "tencent", "symbol": "hf_GC"},
                           {"kind": "yf", "symbol": "GC=F"}],
    },
    "SHFE_AU": {
        "id": "SHFE_AU", "name": "沪金期货主连", "en": "SHFE Gold Futures",
        "category": "futures", "currency": "CNY",
        "backends": [{"kind": "em", "symbol": "113.aum"}],
    },
    "SGE_AU9999": {
        "id": "SGE_AU9999", "name": "上金所Au9999", "en": "SGE Au99.99",
        "category": "spot", "currency": "CNY",
        "backends": [{"kind": "ak_sge"}],
    },
    "PAPER_GOLD": {
        "id": "PAPER_GOLD", "name": "纸黄金(代理)", "en": "Paper Gold (proxy)",
        "category": "paper", "currency": "CNY",
        # 各行已停新开办且无公开行情接口：用 Au9999/XAU + USDCNY 代理
        "proxy": True,
        "proxy_of": ["XAU", "SGE_AU9999", "USDCNY"],
        "proxy_note": "无公开行情接口，以 Au9999/XAU×USDCNY 代理，"
                      "与各银行纸黄金/积存金价格存在小幅差异",
        "backends": [],
    },
    # ── 基金类 ──
    "ETF_518880": {
        "id": "ETF_518880", "name": "华安黄金ETF", "en": "Gold ETF 518880",
        "category": "etf", "currency": "CNY",
        "backends": [{"kind": "em", "symbol": "1.518880"},
                     {"kind": "ak_etf", "symbol": "518880"}],
    },
    "ETF_159937": {
        "id": "ETF_159937", "name": "博时黄金ETF", "en": "Gold ETF 159937",
        "category": "etf", "currency": "CNY",
        "backends": [{"kind": "em", "symbol": "0.159937"},
                     {"kind": "ak_etf", "symbol": "159937"}],
    },
    "ETF_159934": {
        "id": "ETF_159934", "name": "易方达黄金ETF", "en": "Gold ETF 159934",
        "category": "etf", "currency": "CNY",
        "backends": [{"kind": "em", "symbol": "0.159934"},
                     {"kind": "ak_etf", "symbol": "159934"}],
    },
    "GLD": {
        "id": "GLD", "name": "SPDR黄金ETF(美)", "en": "SPDR Gold Shares",
        "category": "etf", "currency": "USD",
        "backends": [{"kind": "yf", "symbol": "GLD"}],
    },
    # ── 黄金股类 ──
    "GOLD_STOCK_INDEX": {
        "id": "GOLD_STOCK_INDEX", "name": "贵金属板块指数", "en": "CN Precious Metals Board",
        "category": "index", "currency": "CNY",
        "proxy_note": "以东财贵金属行业板块(90.BK1047)代理申万/中证黄金产业指数",
        "backends": [{"kind": "em", "symbol": "90.BK1047"}],
    },
    "GOLD_STOCK_ETF": {
        "id": "GOLD_STOCK_ETF", "name": "黄金股ETF", "en": "Gold Stock ETF",
        "category": "stock_etf", "currency": "CNY",
        "proxy_note": "场内黄金股ETF样本，可在 config.yaml 增删代码",
        "backends": [{"kind": "em", "symbol": "1.159562"}],
    },
    "GDX": {
        "id": "GDX", "name": "全球金矿股ETF", "en": "VanEck Gold Miners ETF",
        "category": "stock_etf", "currency": "USD",
        "backends": [{"kind": "yf", "symbol": "GDX"}],
    },
    # ── 辅助序列（因子用） ──
    "USDCNY": {
        "id": "USDCNY", "name": "美元兑人民币", "en": "USD/CNY",
        "category": "fx", "currency": "CNY", "supporting": True,
        "backends": [{"kind": "yf", "symbol": "CNY=X"},
                     {"kind": "em", "symbol": "133.USDCNH"}],
    },
    "DXY": {
        "id": "DXY", "name": "美元指数", "en": "US Dollar Index",
        "category": "macro", "currency": "USD", "supporting": True,
        "backends": [{"kind": "em", "symbol": "100.DXY"},
                     {"kind": "yf", "symbol": "DX-Y.NYB"}],
    },
    "VIX": {
        "id": "VIX", "name": "VIX恐慌指数", "en": "CBOE Volatility Index",
        "category": "macro", "currency": "USD", "supporting": True,
        "backends": [{"kind": "em", "symbol": "100.VIX"},
                     {"kind": "yf", "symbol": "^VIX"}],
    },
    "SPX": {
        "id": "SPX", "name": "标普500", "en": "S&P 500",
        "category": "macro", "currency": "USD", "supporting": True,
        "backends": [{"kind": "em", "symbol": "100.SPX"},
                     {"kind": "yf", "symbol": "^GSPC"}],
    },
    "SILVER": {
        "id": "SILVER", "name": "COMEX白银", "en": "COMEX Silver",
        "category": "macro", "currency": "USD", "supporting": True,
        "backends": [{"kind": "em", "symbol": "101.SI00Y"},
                     {"kind": "yf", "symbol": "SI=F"}],
        "quote_backends": [{"kind": "em", "symbol": "101.SI00Y"},
                           {"kind": "sina", "symbol": "hf_SI"},
                           {"kind": "tencent", "symbol": "hf_SI"},
                           {"kind": "yf", "symbol": "SI=F"}],
    },
    "WTI": {
        "id": "WTI", "name": "WTI原油", "en": "WTI Crude Oil",
        "category": "macro", "currency": "USD", "supporting": True,
        "backends": [{"kind": "em", "symbol": "102.CL00Y"},
                     {"kind": "yf", "symbol": "CL=F"}],
    },
}

_MAIN_CATEGORIES = {"spot", "futures", "paper", "etf", "index", "stock_etf"}


def get_instrument(iid: str) -> dict:
    """取标的定义；未知 id 抛 KeyError（CLI 层转友好报错）。"""
    iid = str(iid).strip().upper()
    if iid not in INSTRUMENTS:
        known = ", ".join(sorted(k for k, v in INSTRUMENTS.items()
                                 if not v.get("supporting")))
        raise KeyError(f"未知标的: {iid}。可用标的: {known}")
    return INSTRUMENTS[iid]


def list_instruments(category: Optional[str] = None,
                     main_only: bool = False,
                     include_supporting: bool = False) -> List[dict]:
    """列出标的（默认只列主标的，不含辅助序列）。"""
    out = []
    for ins in INSTRUMENTS.values():
        if category and ins.get("category") != category:
            continue
        if main_only and ins.get("supporting"):
            continue
        if not include_supporting and ins.get("supporting"):
            continue
        out.append(ins)
    return out


def register_extra(entries: List[dict]) -> int:
    """从 config.yaml 注册自定义标的（ETF 代码等），返回新增数。

    config 示例:
      extra_instruments:
        - {id: ETF_518880X, name: 我的自选黄金ETF, category: etf,
           currency: CNY, backends: [{kind: em, symbol: "1.518880"}]}
    """
    n = 0
    for e in entries or []:
        try:
            iid = str(e["id"]).strip().upper()
            if not iid or iid in INSTRUMENTS:
                continue
            ins = {
                "id": iid, "name": str(e.get("name", iid)),
                "en": str(e.get("en", iid)),
                "category": str(e.get("category", "etf")),
                "currency": str(e.get("currency", "CNY")),
                "backends": list(e.get("backends") or []),
            }
            if e.get("supporting"):
                ins["supporting"] = True
            if e.get("proxy_note"):
                ins["proxy_note"] = str(e["proxy_note"])
            if e.get("quote_backends"):
                ins["quote_backends"] = list(e["quote_backends"])
            INSTRUMENTS[iid] = ins
            n += 1
        except (KeyError, TypeError):
            continue
    return n
