#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""200年黄金长史分析（long_history.py）

数据: data/gold_long_history_1800.csv（随包年度数据集，1800-2024，
  由 scripts/build_long_history.py 从公开来源整理生成，可重跑更新）
现实拼接: 数据集止于 2024，load 时可用实时行情（em/yf）拼接最新点位。
诚实约束: 1971 年前为金本位/布雷顿森林固定价时代，名义价格由官方法令
  决定、不可作为统计预测对象——长史分析以自由浮动期(1968+)为主预测锚，
  固定价时代仅作长期实际价格(通胀调整)与牛熊周期背景。
"""
from __future__ import annotations

import math
import sys
from typing import Dict, List, Optional, Tuple

from gold_advisor.errors import safe_float
from gold_advisor.data_prices import fetch_history

LONG_HISTORY_CSV = None  # 延迟解析，避免 import 期 I/O

#: 周期 → 回看年数（<1y 的短周期走实时K线，不经本模块）
SPAN_YEARS: Dict[str, Optional[float]] = {
    "3y": 3, "5y": 5, "10y": 10, "20y": 20, "30y": 30,
    "50y": 50, "100y": 100, "150y": 150, "200y": 200, "all": None,
}

#: 时代划分与说明
REGIMES = {
    "gold_standard": {
        "name": "金本位时代", "span": "1800-1933",
        "note": "官方金价由铸币法定价（$19.39→$20.67/oz），名义价固定，"
                "仅作背景；通胀调整后的实际购买力波动有意义",
    },
    "bretton_woods": {
        "name": "布雷顿森林时代", "span": "1934-1967",
        "note": "$35/oz 官方平价（1934黄金储备法案），民间金市长期关闭，"
                "名义价无市场信息量",
    },
    "free_float": {
        "name": "自由浮动时代", "span": "1968至今",
        "note": "伦敦金市场重启双价制→1971金本位终结，价格由市场决定，"
                "是唯一可统计建模的预测区间",
    },
}

_MEMO: dict = {}


def _csv_path():
    global LONG_HISTORY_CSV
    if LONG_HISTORY_CSV is None:
        from pathlib import Path
        LONG_HISTORY_CSV = (Path(__file__).resolve().parents[1] / "data" /
                            "gold_long_history_1800.csv")
    return LONG_HISTORY_CSV


def load_long_history() -> List[dict]:
    """加载长史数据集 → [{date, price, cpi, real_price, regime, source}]。

    date 为 "YYYY"（年度均值）。按年份升序；文件缺失/损坏返回 []。
    """
    global _MEMO
    if "rows" in _MEMO:
        return _MEMO["rows"]
    p = _csv_path()
    rows: List[dict] = []
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        _MEMO["rows"] = []
        _MEMO["error"] = f"读取失败: {e}"
        print(f"[long-history] 长史数据集读取失败（{p}: {e}）→ 长史分析跳过",
              file=sys.stderr)
        return []
    except UnicodeError as e:
        # 文件被写坏/编码不是 UTF-8：不能让它穿透（三端同死），
        # 只丢长史这一部分，其余章节照常出。
        _MEMO["rows"] = []
        _MEMO["error"] = f"编码异常: {e}"
        print(f"[long-history] 长史数据集编码异常（{p}: {e}）→ "
              f"文件可能损坏或非 UTF-8 编码，长史分析跳过", file=sys.stderr)
        return []
    if len(lines) < 2:
        _MEMO["rows"] = []
        return []
    header = [h.strip() for h in lines[0].split(",")]
    idx = {name: i for i, name in enumerate(header)}
    for ln in lines[1:]:
        parts = [x.strip() for x in ln.split(",")]
        if len(parts) < len(header):
            continue
        price = safe_float(parts[idx["price_usd"]], 0.0)
        cpi = safe_float(parts[idx.get("cpi_1982_84", -1)], 0.0)
        if price <= 0:
            continue
        rows.append({
            "date": parts[idx["date"]],
            "price": price,
            "cpi": cpi,
            "real_price": round(price / cpi * 100.0, 2) if cpi > 0 else None,
            "regime": parts[idx["regime"]],
            "source": parts[idx["source"]] if "source" in idx else "",
        })
    rows.sort(key=lambda r: r["date"])
    _MEMO["rows"] = rows
    return rows


def reset_memo() -> None:
    global _MEMO
    _MEMO = {}


def splice_live(rows: List[dict], max_live_days: int = 30) -> List[dict]:
    """用实时 COMEX/伦敦金数据拼接数据集尾部（2025 至今）。"""
    live = fetch_history("GC", days=max_live_days)
    live_rows = live.get("rows") or []
    if not live_rows:
        live = fetch_history("XAU", days=max_live_days)
        live_rows = live.get("rows") or []
    if not live_rows:
        return rows
    have = {r["date"] for r in rows}
    out = list(rows)
    for r in live_rows:
        d = str(r.get("date", ""))[:10]
        year = d[:4]
        if year <= "2024" or d in have:
            continue
        out.append({"date": d, "price": float(r.get("close") or 0.0),
                    "cpi": 0.0, "real_price": None,
                    "regime": "free_float", "source": "live"})
    # 活跃交易日按日粒度拼接在年度均值之后（date 字符串排序兼容）
    out.sort(key=lambda r: r["date"])
    return out


def _slice_by_years(rows: List[dict], years: Optional[float]) -> List[dict]:
    if years is None or not rows:
        return list(rows)
    last_year = float(rows[-1]["date"][:4])
    cutoff = last_year - years
    out = [r for r in rows if float(r["date"][:4]) >= cutoff]
    return out or list(rows)


def _max_drawdown(prices: List[float]) -> float:
    peak = prices[0] if prices else 0.0
    mdd = 0.0
    for p in prices:
        if p <= 0:
            continue
        peak = max(peak, p)
        if peak > 0:
            mdd = min(mdd, p / peak - 1.0)
    return round(mdd, 4)


def _annual_returns(rows: List[dict]) -> List[float]:
    """年度收益率序列（相邻年份比；混入日粒度 live 点时跳过同年重复）。"""
    rets: List[float] = []
    prev: Optional[Tuple[str, float]] = None
    for r in rows:
        y = r["date"][:4]
        if prev and y != prev[0] and prev[1] > 0 and r["price"] > 0:
            rets.append(r["price"] / prev[1] - 1.0)
        prev = (y, r["price"])
    return rets


def analyze_span(span: str = "200y", use_live_splice: bool = False) -> dict:
    """分析指定周期 → 涨跌幅/CAGR/回撤/波动/牛熊背景。

    结果按 (span, use_live_splice) 记忆化：builder 与 document 两层都要
    200y 长史，缓存后只算一次（缓存随 reset_memo() 一并清空）。

    Returns:
        {span, years, start/end: {date, price, real_price},
         total_chg_pct, cagr_pct, real_total_chg_pct, real_cagr_pct,
         max_drawdown_pct, annual_vol_pct, best/worst: {year, chg_pct},
         regime_note, data_points, price_series: {dates, prices}}
    """
    key = f"span:{span}:{int(bool(use_live_splice))}"
    cached = _MEMO.get(key)
    if cached is not None:
        return dict(cached)
    try:
        result = _analyze_span(span, use_live_splice)
    except Exception as e:  # noqa: BLE001 数据层保证不抛异常
        # 长史只是报告的一个章节：任何意外都不应让整份报告失败。
        print(f"[long-history] 长史分析失败（{span}: {e}）→ 该章节跳过",
              file=sys.stderr)
        result = {"span": span, "error": f"长史分析失败: {e}",
                  "hint": "检查 data/gold_long_history_1800.csv 是否完整"
                          "（可重跑 scripts/build_long_history.py 重建）"}
    _MEMO[key] = result
    return dict(result)


def _analyze_span(span: str = "200y", use_live_splice: bool = False) -> dict:
    rows = load_long_history()
    if use_live_splice:
        rows = splice_live(rows)
    if not rows:
        return {"span": span, "error": "长史数据集缺失",
                "hint": "运行 scripts/build_long_history.py 重建"}
    years = SPAN_YEARS.get(span)
    if years is None and span != "all":
        return {"span": span,
                "error": f"不支持的周期: {span}",
                "hint": f"可选: {', '.join(SPAN_YEARS)}"}
    sliced = _slice_by_years(rows, years)
    prices = [r["price"] for r in sliced]
    start, end = sliced[0], sliced[-1]
    n_span_years = max(len(set(r["date"][:4] for r in sliced)) - 1, 1)
    total_chg = end["price"] / start["price"] - 1.0 if start["price"] else 0.0
    cagr = ((end["price"] / start["price"]) ** (1.0 / n_span_years) - 1.0
            if start["price"] > 0 and end["price"] > 0 else 0.0)

    real_start = next((r for r in sliced if r.get("real_price")), None)
    real_end = next((r for r in reversed(sliced) if r.get("real_price")), None)
    real_total = real_cagr = None
    if real_start and real_end and real_start["date"] != real_end["date"]:
        real_total = (real_end["real_price"] / real_start["real_price"] - 1.0)
        yrs = int(real_end["date"][:4]) - int(real_start["date"][:4])
        if yrs > 0 and real_start["real_price"] > 0:
            real_cagr = (real_end["real_price"] / real_start["real_price"]
                         ) ** (1.0 / yrs) - 1.0

    rets = _annual_returns(sliced)
    vol = (math.sqrt(sum((r - sum(rets) / len(rets)) ** 2 for r in rets)
                     / max(len(rets) - 1, 1)) * 100.0) if len(rets) > 2 else None
    # 最好/最差年份（相邻年份收益）
    best = worst = None
    prev = None
    for r in sliced:
        if prev and prev["price"] > 0 and r["date"][:4] != prev["date"][:4]:
            chg = r["price"] / prev["price"] - 1.0
            cand = {"year": r["date"][:4], "chg_pct": round(chg * 100, 2)}
            if best is None or chg > best["chg_pct"] / 100:
                best = cand
            if worst is None or chg < worst["chg_pct"] / 100:
                worst = cand
        prev = r

    regime_counts: Dict[str, int] = {}
    for r in sliced:
        regime_counts[r["regime"]] = regime_counts.get(r["regime"], 0) + 1
    notes = [REGIMES[k]["name"] + f"({REGIMES[k]['span']})"
             for k in ("gold_standard", "bretton_woods", "free_float")
             if regime_counts.get(k)]

    return {
        "span": span,
        "years": n_span_years,
        "start": {"date": start["date"], "price": start["price"],
                  "real_price": start.get("real_price")},
        "end": {"date": end["date"], "price": end["price"],
                "real_price": end.get("real_price")},
        "total_chg_pct": round(total_chg * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "real_total_chg_pct": round(real_total * 100, 2) if real_total is not None else None,
        "real_cagr_pct": round(real_cagr * 100, 2) if real_cagr is not None else None,
        "max_drawdown_pct": round(_max_drawdown(prices) * 100, 2),
        "annual_vol_pct": round(vol, 2) if vol is not None else None,
        "best_year": best, "worst_year": worst,
        "regimes_covered": notes,
        "fixed_price_warning": ("区间含金本位/布雷顿森林固定价时代，名义涨跌幅"
                                "含官方定价切换，不可直接解读为市场回报"
                                if regime_counts.get("gold_standard")
                                or regime_counts.get("bretton_woods") else ""),
        "data_points": len(sliced),
        "price_series": {"dates": [r["date"] for r in sliced],
                         "prices": prices},
    }


def regimes_summary() -> dict:
    """三大时代总览（长史报告的背景章节）。"""
    rows = load_long_history()
    out = {}
    for key, meta in REGIMES.items():
        sub = [r for r in rows if r["regime"] == key]
        if not sub:
            out[key] = {**meta, "data_points": 0}
            continue
        start, end = sub[0], sub[-1]
        yrs = int(end["date"][:4]) - int(start["date"][:4])
        chg = (end["price"] / start["price"] - 1.0) if start["price"] else 0.0
        real_chg = None
        rs = next((r for r in sub if r.get("real_price")), None)
        re_ = next((r for r in reversed(sub) if r.get("real_price")), None)
        if rs and re_ and rs.get("real_price"):
            real_chg = re_["real_price"] / rs["real_price"] - 1.0
        rets = _annual_returns(sub)
        avg_ret = sum(rets) / len(rets) if rets else 0.0
        out[key] = {**meta, "data_points": len(sub),
                    "start": {"date": start["date"], "price": start["price"]},
                    "end": {"date": end["date"], "price": end["price"]},
                    "total_chg_pct": round(chg * 100, 2),
                    "real_total_chg_pct": round(real_chg * 100, 2) if real_chg is not None else None,
                    "avg_annual_ret_pct": round(avg_ret * 100, 2),
                    "max_drawdown_pct": round(_max_drawdown(
                        [r["price"] for r in sub]) * 100, 2),
                    "years": yrs}
    return out


def percentile_of_current(current_price: Optional[float] = None) -> dict:
    """当前金价在 1968+ 自由浮动期的历史分位（长视野锚）。"""
    rows = [r for r in load_long_history() if r["regime"] == "free_float"]
    if not rows:
        return {"error": "数据缺失"}
    if current_price is None:
        q = fetch_history("GC", days=10)
        live = q.get("rows") or []
        current_price = live[-1]["close"] if live else rows[-1]["price"]
    prices = sorted(r["price"] for r in rows)
    below = sum(1 for p in prices if p <= current_price)
    pct = below / len(prices) * 100.0
    peak = max(prices)
    return {"current_price": round(current_price, 2),
            "percentile_since_1968": round(pct, 1),
            "sample_points": len(prices),
            "nominal_peak": peak,
            "off_peak_pct": round((current_price / peak - 1.0) * 100, 2)
            if peak else None,
            "note": "分位基于年度均值序列（1968起），含名义价格，"
                    "未做通胀调整；通胀调整分位见 real_price 序列"}
