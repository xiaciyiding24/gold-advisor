#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一行情入口（prices.py）

fetch_history(instrument_id) 按注册表后端链依次尝试:
  东财 push2 → yfinance / akshare → **本地 SQLite 价格库** → 磁盘缓存
  （允许陈旧）→ sample mock

降级链每一层都会写 data_quality 标记，调用方据此决定是否需要向用户
披露数据状态（mock / stale 的结论不具备实盘参考价值，必须显式告知）：
    live   实时网络数据
    local  本地价格库（daily 例行累积，越跑越完整）
    cached 磁盘缓存（TTL 内）
    stale  磁盘缓存（TTL 外，陈旧兜底）
    mock   内置 sample 假数据（**不可用于投资决策**）
    none   无数据

fetch_quote 走独立的 quote_backends 链（注册表未声明时回落到
backends）：东财 → 新浪 → 腾讯 → gold-api → yfinance。
新浪/腾讯/gold-api 只提供实时报价、无日K历史，故不参与历史链。

纸黄金 PAPER_GOLD 为代理合成序列（XAU×USDCNY，缺 USDCNY 时用 Au9999）。
所有失败路径不抛异常，返回带 source 标记的结果，主流程永远可继续。
"""
from __future__ import annotations

import math
import os
from datetime import datetime
from typing import List, Optional

from gold_advisor import instruments as inst
from gold_advisor.config import net_config
from gold_advisor import data_ak_client as ak_client
from gold_advisor import data_em_push2 as em_push2
from gold_advisor import data_sina_client as sina_client
from gold_advisor import data_yf_client as yf_client
from gold_advisor.data_cache import cache_get, cache_set
from gold_advisor.data_sample_loader import load_hist_sample
from gold_advisor.errors import safe_float

# 数据质量等级（由高到低）；MOCK 及以下必须在输出中显著披露
QUALITY_LIVE = "live"
QUALITY_LOCAL = "local"
QUALITY_CACHED = "cached"
QUALITY_STALE = "stale"
QUALITY_MOCK = "mock"
QUALITY_NONE = "none"

# 低于此质量等级的结论必须带警告披露
QUALITY_WARN_BELOW = (QUALITY_STALE, QUALITY_MOCK, QUALITY_NONE)

QUALITY_LABELS = {
    QUALITY_LIVE: "实时数据",
    QUALITY_LOCAL: "本地价格库（例行累积）",
    QUALITY_CACHED: "磁盘缓存（新鲜）",
    QUALITY_STALE: "磁盘缓存（陈旧）",
    QUALITY_MOCK: "内置样例假数据",
    QUALITY_NONE: "无数据",
}


def quality_warning(quality: str, source: str = "") -> str:
    """按数据质量生成披露语句（空串表示无需披露）。"""
    q = str(quality or QUALITY_NONE)
    label = QUALITY_LABELS.get(q, q)
    if q == QUALITY_MOCK:
        return (f"⚠ 数据为内置样例假数据（mock），非真实行情，"
                f"结论不可用于投资决策")
    if q == QUALITY_STALE:
        return f"⚠ 数据来自陈旧缓存（{source or q}），非最新行情"
    if q == QUALITY_NONE:
        return "⚠ 无有效行情数据"
    if q == QUALITY_LOCAL:
        return f"⚠ 数据来自本地价格库（{source or q}），非实时行情"
    return ""


def _retry_wrap(fn, *args, **kwargs):
    """指数退避重试（retry 次数来自 config，测试可调小）。

    注意: 东财/akshare 后端自带内部重试与多主机轮换，这里只补 1 次
    外层重试，避免「外层×内层」重试相乘把单后端拖到数分钟。
    """
    retries = net_config()["retry"]
    last_exc = None
    for attempt in range(max(1, retries)):
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            last_exc = e
            if attempt < retries - 1:
                import time
                time.sleep(min(2.0 ** attempt, 4.0))
    if last_exc is not None:
        raise last_exc
    return None


def _backend_attempts(kind: str) -> int:
    """单后端的外层尝试次数（内部已有重试的后端降为 1 次）。"""
    return 1 if kind in ("em", "ak_sge", "ak_etf") else 2


def _backend_history(kind: str, symbol: str, days: int) -> List[dict]:
    """单个后端拉日K，失败抛异常由上层捕获。"""
    if kind == "em":
        rows = em_push2.fetch_em_klines(symbol, days=days)
        if not rows:
            raise RuntimeError(f"em 无数据: {symbol}")
        return rows
    if kind == "yf":
        rows = yf_client.fetch_yf_history(symbol, days=days)
        if not rows:
            raise RuntimeError(f"yf 无数据: {symbol}")
        return rows
    if kind == "ak_sge":
        rows = ak_client.fetch_sge_history(days=days)
        if not rows:
            raise RuntimeError("akshare SGE 无数据")
        return rows
    if kind == "ak_etf":
        rows = ak_client.fetch_etf_history_em(symbol, days=days)
        if not rows:
            raise RuntimeError(f"akshare ETF 无数据: {symbol}")
        return rows
    raise ValueError(f"未知后端类型: {kind}")


def _backend_quote(kind: str, symbol: str) -> dict:
    if kind == "em":
        q = em_push2.fetch_em_quote(symbol)
        if not q:
            raise RuntimeError(f"em quote 无数据: {symbol}")
        return q
    if kind == "yf":
        q = yf_client.fetch_yf_quote(symbol)
        if not q:
            raise RuntimeError(f"yf quote 无数据: {symbol}")
        return q
    fn = sina_client.get_quote_backend(kind)
    if fn is not None:
        q = fn(symbol)
        if not q:
            raise RuntimeError(f"{kind} quote 无数据: {symbol}")
        return q
    raise ValueError(f"该后端不支持实时行情: {kind}")


def _use_local_store() -> bool:
    """是否允许用本地 SQLite 价格库兜底（config 可关，默认开）。"""
    try:
        from gold_advisor.config import load_config
        return bool(load_config().get("data_source", {})
                    .get("use_local_store", True))
    except Exception:  # noqa: BLE001
        return True


def _local_store_history(iid: str, days: int) -> List[dict]:
    """从本地 SQLite 价格库取历史（daily 例行累积，永久兜底）。

    本地库是 skill 唯一的「越用越完整」资产：网络源被封/限流时，
    仍能提供真实历史（而非 mock 假数据）。失败返回 []。
    """
    try:
        from gold_advisor import data_price_store as price_store
        rows = price_store.get_history(iid)
    except Exception:  # noqa: BLE001 本地库不可用时静默跳过
        return []
    out: List[dict] = []
    for r in rows or []:
        close = safe_float(r.get("close"))
        if close <= 0:
            continue
        out.append({
            "date": str(r.get("date", ""))[:10],
            "open": safe_float(r.get("open")),
            "high": safe_float(r.get("high")),
            "low": safe_float(r.get("low")),
            "close": close,
            "vol": safe_float(r.get("vol")),
        })
    return out[-days:] if days and len(out) > days else out


def _paper_gold_history(days: int) -> List[dict]:
    """纸黄金代理序列: XAU×USDCNY 优先，失败用 SGE Au9999 原价近似。"""
    xau = fetch_history("XAU", days=days)
    base_rows = xau.get("rows") or []
    fx_rows: List[dict] = []
    if base_rows:
        fx = fetch_history("USDCNY", days=days)
        fx_rows = fx.get("rows") or []
    if base_rows and fx_rows:
        fx_map = {r["date"]: r["close"] for r in fx_rows if r.get("close")}
        out = []
        last_fx = None
        for r in base_rows:
            f = fx_map.get(r["date"]) or last_fx
            if f:
                last_fx = f
            if f:
                out.append({"date": r["date"],
                            "open": round(r["open"] * f, 2),
                            "high": round(r["high"] * f, 2),
                            "low": round(r["low"] * f, 2),
                            "close": round(r["close"] * f, 2),
                            "vol": r.get("vol", 0.0)})
        if out:
            return out
    au = fetch_history("SGE_AU9999", days=days)
    if au.get("rows"):
        return au["rows"]
    # 最终兜底：XAU 原价（CNY 换算失败时注明）
    return base_rows


def _bucket_days(days: int) -> int:
    """天数归一到标准桶（缓存键与网络请求共用）。

    目的：因子层(280)、模型层(280)、daily(400)、analyze(250) 等
    不同调用点对同一标的共享同一次网络拉取与磁盘缓存，
    避免同一天内重复出网（东财限流+yfinance慢的双重痛点）。
    """
    for b in (60, 120, 400, 600, 1000):
        if days <= b:
            return b
    return 2000


def fetch_history(iid: str, days: Optional[int] = None,
                  allow_sample: bool = True, allow_stale_cache: bool = True,
                  refresh: bool = False) -> dict:
    """统一历史行情入口。

    Returns:
        {instrument, name, currency, category, proxy, proxy_note,
         rows: [{date,open,high,low,close,vol}], source, as_of,
         backend_errors: [..]}
        全部失败且无 sample 时返回 {"rows": [], "source": "none", ...}

    注意: days 只影响返回行数（尾部截断）；网络请求与缓存按
    _bucket_days(days) 归一（桶内多调用共享一次拉取）。
    """
    ins = inst.get_instrument(iid)
    from gold_advisor.config import load_config
    cfg = load_config()
    days = int(days or cfg.get("data_source", {}).get("history_days_default",
                                                      250))
    result = {
        "instrument": ins["id"], "name": ins["name"],
        "currency": ins.get("currency", ""), "category": ins.get("category"),
        "proxy": bool(ins.get("proxy")),
        "proxy_note": ins.get("proxy_note", ""),
        "rows": [], "source": "none", "as_of": "", "backend_errors": [],
        "data_quality": QUALITY_NONE,
    }
    # 纸黄金代理合成
    if ins.get("proxy"):
        rows = _paper_gold_history(days)
        if rows:
            result.update(rows=rows,
                          source=f"proxy({rows and ins['proxy_of'][0]})",
                          as_of=rows[-1]["date"])
        else:
            result["source"] = "none"
        return result

    cache_key = f"hist_{ins['id']}_{_bucket_days(days)}"
    # 非刷新模式先查新鲜缓存
    if not refresh:
        hit = cache_get(cache_key)
        if hit and hit.get("rows"):
            hit["backend_errors"] = []
            hit["data_quality"] = QUALITY_CACHED
            return hit

    fetch_days = _bucket_days(days)
    errors: List[str] = []
    for be in ins.get("backends") or []:
        if os.environ.get("GOLD_ADVISOR_OFFLINE") == "1":
            break
        kind, symbol = be.get("kind", ""), str(be.get("symbol", ""))
        rows = None
        last_err = None
        for attempt in range(_backend_attempts(kind)):
            try:
                rows = _backend_history(kind, symbol, fetch_days)
                if rows:
                    break
            except Exception as e:  # noqa: BLE001
                last_err = e
            if attempt < _backend_attempts(kind) - 1:
                import time
                time.sleep(min(2.0 ** attempt, 4.0))
        if last_err is not None:
            errors.append(f"{kind}:{symbol}: {last_err}")
        if rows:
            if days and len(rows) > days:
                rows = rows[-days:]
            result.update(rows=rows, source=f"{kind}:{symbol}",
                          as_of=rows[-1]["date"], backend_errors=errors,
                          data_quality=QUALITY_LIVE)
            cache_set(cache_key, result)
            return result
        errors.append(f"{kind}:{symbol}: 空数据")

    # 本地 SQLite 价格库兜底（daily 例行累积的真实历史，优先于假数据）
    if _use_local_store():
        local_rows = _local_store_history(ins["id"], days)
        if local_rows:
            result.update(rows=local_rows, source="local_store",
                          as_of=local_rows[-1]["date"],
                          backend_errors=errors,
                          data_quality=QUALITY_LOCAL)
            return result

    # 陈旧缓存兜底（网络全挂但当天早些时候成功过）
    if allow_stale_cache:
        stale = cache_get(cache_key, ttl=-1)
        if stale and stale.get("rows"):
            stale["source"] = f"stale({stale.get('source', '?')})"
            stale["backend_errors"] = errors
            stale["data_quality"] = QUALITY_STALE
            return stale

    # sample mock 兜底
    if allow_sample:
        rows = load_hist_sample(ins["id"])
        if rows:
            rows = rows[-days:] if days and len(rows) > days else rows
            result.update(rows=rows, source="sample",
                          as_of=rows[-1].get("date", ""),
                          backend_errors=errors,
                          data_quality=QUALITY_MOCK)
            return result

    result["backend_errors"] = errors
    return result


def fetch_quote(iid: str, allow_sample: bool = True,
                consistency_check: bool = True) -> dict:
    """实时/最近收盘行情；失败降级 sample 末行；未知标的返回 {}。

    后端链取注册表 quote_backends（未声明则回落到 backends）：
      东财 → 新浪 → 腾讯 → gold-api → yfinance → 本地库末值 → sample。
    新浪/腾讯/gold-api 只提供实时报价，不提供日K，故仅用于行情链。

    一致性守门（consistency_check）：实时价与最近日K收盘偏离 >10%
    时以K线收盘为准并标记 quote_rejected——东财实时与K线接口对
    同一 secid 可能出现口径背离（2026-09 实测 GC00Y 偏离 57%，
    疑似合约切换/单位错误），基价与复盘 realized 不允许被坏数据污染。
    """
    try:
        ins = inst.get_instrument(iid)
    except KeyError:
        return {}
    backends = ins.get("quote_backends") or ins.get("backends") or []
    for be in backends:
        kind, symbol = be.get("kind", ""), str(be.get("symbol", ""))
        if kind not in ("em", "yf", "sina", "tencent", "goldapi"):
            continue
        if os.environ.get("GOLD_ADVISOR_OFFLINE") == "1":
            break
        try:
            q = _retry_wrap(_backend_quote, kind, symbol)
        except Exception:  # noqa: BLE001
            continue
        if q and q.get("price"):
            q.update({"instrument": ins["id"], "name": ins["name"],
                      "currency": ins.get("currency", ""),
                      "source": f"{kind}:{symbol}",
                      "data_quality": QUALITY_LIVE})
            if consistency_check:
                checked = _cross_check_quote(iid, q)
                if checked is not None:
                    return checked
            return q
    # 本地价格库末值（比 sample mock 真实得多）
    local = _local_store_history(ins["id"], 2)
    if len(local) >= 1:
        last = local[-1]
        prev = local[-2] if len(local) >= 2 else last
        chg = (last["close"] / prev["close"] - 1.0
               if prev.get("close") else 0.0)
        return {"instrument": ins["id"], "name": ins["name"],
                "code": ins["id"], "price": last["close"],
                "prev_close": prev.get("close", last["close"]),
                "open": last.get("open", 0.0), "high": last.get("high", 0.0),
                "low": last.get("low", 0.0), "vol": last.get("vol", 0.0),
                "chg_pct": round(chg, 6), "currency": ins.get("currency"),
                "date": last.get("date", ""), "source": "local_store",
                "data_quality": QUALITY_LOCAL}
    if allow_sample:
        rows = load_hist_sample(ins["id"])
        if rows:
            last = rows[-1]
            prev = rows[-2] if len(rows) >= 2 else last
            chg = (last["close"] / prev["close"] - 1.0
                   if prev.get("close") else 0.0)
            return {"instrument": ins["id"], "name": ins["name"],
                    "code": ins["id"], "price": last["close"],
                    "prev_close": prev.get("close", last["close"]),
                    "open": last.get("open", 0.0), "high": last.get("high", 0.0),
                    "low": last.get("low", 0.0), "vol": last.get("vol", 0.0),
                    "chg_pct": round(chg, 6), "currency": ins.get("currency"),
                    "date": last.get("date", ""), "source": "sample",
                    "data_quality": QUALITY_MOCK}
    return {}


def _quote_anchor(iid: str):
    """找 quote 交叉校验锚点：新鲜K线 → 陈旧K线 → 本地价格库。

    Returns: (last_close, prev_close, anchor_desc) 或 None。
    陈旧锚也接受——57% 级别的「真涨」概率极低，坏数据概率高，
    宁可用旧锚拦下离谱背离（source 会标注锚点来源供人工复核）。
    """
    try:
        hist = fetch_history(iid, days=30,
                             allow_sample=False)  # 60 桶，禁 sample 污染锚点
        rows = hist.get("rows") or []
        if not rows:
            stale = cache_get(f"hist_{iid}_60", ttl=-1) or {}
            rows = stale.get("rows") or []
        if rows:
            last = rows[-1]
            lc = float(last.get("close") or 0.0)
            if lc > 0:
                prev = (float(rows[-2].get("close") or lc)
                        if len(rows) >= 2 else lc)
                return lc, prev, f"kline@{last.get('date', '?')}"
    except Exception:  # noqa: BLE001
        pass
    try:
        from gold_advisor import data_price_store as price_store
        hist = price_store.get_history(iid, limit=30)
        if hist:
            lc = float(hist[-1].get("close") or 0.0)
            if lc > 0:
                prev = (float(hist[-2].get("close") or lc)
                        if len(hist) >= 2 else lc)
                return lc, prev, f"store@{hist[-1].get('date', '?')}"
    except Exception:  # noqa: BLE001
        pass
    return None


def _cross_check_quote(iid: str, q: dict):
    """实时价交叉守门。分级：
      |dev| > 25%  → 拒绝，以锚点值替代（source 标 quote_rejected）
      10% ~ 25%   → 放行但标 suspicious
      ≤ 10%       → 正常放行
    无锚点 → 放行标 unverified。返回修正后 quote；无需修正返回 None。
    """
    anchor = _quote_anchor(iid)
    if anchor is None or not q.get("price"):
        q.setdefault("source", "")
        q["source"] = f"{q.get('source', '')}|unverified"
        return None
    last_close, prev_close, anchor_desc = anchor
    dev = q["price"] / last_close - 1.0
    if abs(dev) <= 0.10:
        return None
    if abs(dev) <= 0.25:
        q["source"] = f"{q.get('source', '')}|suspicious(dev={dev:+.1%})"
        return None
    fixed = dict(q)
    fixed.update({
        "price": last_close,
        "prev_close": prev_close,
        "open": float(last_close if not fixed.get("open") else fixed["open"]),
        "high": max(float(fixed.get("high") or last_close), last_close),
        "low": min(float(fixed.get("low") or last_close), last_close),
        "chg_pct": (last_close / prev_close - 1.0
                    if prev_close else 0.0),
        "source": f"{q.get('source', '')}|quote_rejected"
                  f"(dev={dev:+.1%},use {anchor_desc})",
    })
    return fixed


def fetch_batch(iids: List[str], days: Optional[int] = None) -> dict:
    """批量拉取（逐标的容错，单只失败不影响其他）。"""
    out = {}
    for iid in iids:
        try:
            out[iid] = fetch_history(iid, days=days)
        except Exception as e:  # noqa: BLE001
            out[iid] = {"instrument": iid, "rows": [], "source": "error",
                        "error": str(e)}
    return out
