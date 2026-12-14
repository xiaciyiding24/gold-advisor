#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跟进分析（kb_followup.py）

预测跟踪闭环的自动化层：
  auto_resolve  到期预测自动复盘（**按到期日收盘价**复盘，不用当前价）
  calibration   概率校准分析（说60%涨的时候真涨了60%吗）
  followup_summary  一次调用聚合：命中率+分标的+分周期+校准

实现价取价规则（重要）：历史实现直接用"当前价"当实现价，导致复盘窗口
≠ 预测周期——mature_at 只是到期时刻，到期后第一次跑批的时点被当成终点
（定时任务 08:30 → 典型漂移 = 名义周期 + 约 9 小时；漏跑一天则误差无上界）。
现在优先取**到期日那天的收盘价**（本地价格库 daily_prices 已累积），
取不到才回退到现价并标注 price_source，供人工判断该条命中率的可信度。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Callable, List, Optional

from gold_advisor import kb_forecast_store as forecast_store

#: 概率分桶（校准分析用）
PROB_BUCKETS = ((0.00, 0.45, "<45%"), (0.45, 0.55, "45~55%"),
                (0.55, 0.65, "55~65%"), (0.65, 1.01, "≥65%"))

#: 本地价格库缺价时，允许用到期日前若干天内的最近收盘价替代
PRICE_LOOKBACK_DAYS = 7


def _default_price_fn(iid: str) -> Optional[float]:
    from gold_advisor.data_prices import fetch_quote
    q = fetch_quote(iid)
    return float(q["price"]) if q and q.get("price") else None


def price_at_date(iid: str, target: str) -> Optional[float]:
    """取本地价格库中 target 日（或之前最近一日）的收盘价。

    Returns: 价格；本地库没覆盖该日期时返回 None
    """
    try:
        tgt = date.fromisoformat(str(target)[:10])
    except (TypeError, ValueError):
        return None
    try:
        from gold_advisor import data_price_store as price_store
        rows = price_store.get_history(iid)
    except Exception:  # noqa: BLE001 本地库不可用 → 走回退
        return None
    best: Optional[tuple] = None
    for r in rows or []:
        try:
            d = date.fromisoformat(str(r.get("date", ""))[:10])
        except (TypeError, ValueError):
            continue
        if d > tgt:
            continue
        if best is None or d > best[0]:
            best = (d, float(r.get("close") or 0.0))
    if not best or best[1] <= 0:
        return None
    if (tgt - best[0]).days > PRICE_LOOKBACK_DAYS:
        return None      # 本地库没覆盖到那段时间 → 不硬凑
    return best[1]


def auto_resolve(price_fn: Optional[Callable[[str], Optional[float]]] = None,
                 iids: Optional[List[str]] = None,
                 now: Optional[datetime] = None,
                 limit: int = 200, db_path=None) -> List[dict]:
    """自动复盘全部到期预测。

    实现价优先取**到期日收盘价**（本地价格库），取不到才回退当前价。

    Args:
        price_fn: iid → 现价（缺省 fetch_quote，离线自动降级 sample）
        iids: 只复盘这些标的
    Returns: [{forecast_id, iid, horizon, direction, hit,
               predicted_ret_pct, realized_ret_pct, price_source}]
    """
    price_fn = price_fn or _default_price_fn
    due = forecast_store.due_forecasts(now=now, db_path=db_path)
    if iids:
        want = {str(x).upper() for x in iids}
        due = [d for d in due if d["iid"] in want]
    price_cache: dict = {}
    results: List[dict] = []
    for d in due[:limit]:
        iid = d["iid"]
        px = None
        realized_date = ""
        price_source = ""
        mature = str(d.get("mature_at") or "")[:10]
        if mature:
            px = price_at_date(iid, mature)
            if px:
                price_source = "mature_at_close"
                realized_date = mature
        if not px:
            # 回退：用当前价（窗口会漂移，标记出来）
            if iid not in price_cache:
                try:
                    price_cache[iid] = price_fn(iid)
                except Exception:  # noqa: BLE001 行情失败不阻断其余标的
                    price_cache[iid] = None
            px = price_cache[iid]
            price_source = "current_price" if px else ""
            realized_date = datetime.now().date().isoformat()
        if not px:
            continue
        r = forecast_store.resolve_forecast(d["id"], float(px),
                                            realized_date=realized_date,
                                            db_path=db_path)
        if r:
            r["iid"] = iid
            r["horizon"] = d["horizon"]
            r["price_source"] = price_source
            r["mature_at"] = mature
            results.append(r)
    return results


def calibration(horizon: Optional[str] = None,
                db_path=None) -> dict:
    """概率校准：按预测上涨概率分桶，对比预测均值与实际上涨频率。

    校准良好的模型应满足 realized_up_rate ≈ avg_prob。

    注意：混合周期的校准表会掩盖问题——1w 与 1y 的概率-胜率关系完全不同。
    因此除总表外，额外给出 `by_horizon` 分周期明细。
    Returns: {n, buckets: [...], by_horizon: {h: {...}}}
    """
    forecast_store.init_db(db_path)
    q = ("SELECT f.prob_up, f.horizon, o.realized_ret_pct FROM forecasts f "
         "JOIN outcomes o ON o.forecast_id=f.id")
    args: list = []
    if horizon:
        q += " WHERE f.horizon=?"
        args.append(horizon)
    with forecast_store._connect(db_path) as conn:
        rows = conn.execute(q, args).fetchall()

    def _buckets(data):
        buckets = [{"bucket": label, "n": 0, "_p": 0.0, "_up": 0}
                   for _, _, label in PROB_BUCKETS]
        for r in data:
            p = float(r["prob_up"] or 0.5)
            ret = float(r["realized_ret_pct"] or 0.0)
            for i, (lo, hi, _) in enumerate(PROB_BUCKETS):
                if lo <= p < hi:
                    buckets[i]["n"] += 1
                    buckets[i]["_p"] += p
                    buckets[i]["_up"] += 1 if ret > 0 else 0
                    break
        out = []
        for b in buckets:
            n = b["n"]
            out.append({"bucket": b["bucket"], "n": n,
                        "avg_prob": round(b["_p"] / n, 3) if n else None,
                        "realized_up_rate": round(b["_up"] / n, 3) if n else None})
        # n 取分桶合计，避免与各桶之和不自洽
        return out, sum(b["n"] for b in out)

    buckets, n_total = _buckets(rows)
    by_h: dict = {}
    if not horizon:
        for r in rows:
            by_h.setdefault(str(r["horizon"] or "?"), []).append(r)
        by_horizon = {}
        for h, data in by_h.items():
            hb, hn = _buckets(data)
            by_horizon[h] = {"n": hn, "buckets": hb}
    else:
        by_horizon = {}
    return {"n": n_total, "horizon": horizon, "buckets": buckets,
            "by_horizon": by_horizon}


def followup_summary(iids: Optional[List[str]] = None,
                     now: Optional[datetime] = None,
                     price_fn: Optional[Callable] = None,
                     auto: bool = True, db_path=None) -> dict:
    """跟进分析聚合入口（daily 命令与 followup 命令共用）。

    Returns: {resolved: [...], overall: {...}, by_iid: {...},
              calibration: {...}, pending: n}
    """
    resolved = []
    if auto:
        resolved = auto_resolve(price_fn=price_fn, iids=iids, now=now,
                                db_path=db_path)
    overall = forecast_store.hit_stats(db_path=db_path)
    by_iid = {}
    for iid in (iids or forecast_store.tracked_iids(db_path=db_path)):
        s = forecast_store.hit_stats(iid=iid, db_path=db_path)
        if s.get("n"):
            by_iid[iid] = s
    return {"resolved": resolved,
            "overall": overall,
            "by_iid": by_iid,
            "calibration": calibration(db_path=db_path),
            "pending": len(forecast_store.due_forecasts(
                now=now, db_path=db_path))}


def summary_markdown(s: dict) -> str:
    """跟进分析 → Markdown（供 daily 报告与知识库同步）。"""
    lines = ["# 黄金预测跟进分析", "",
             f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ""]
    ov = s.get("overall") or {}
    if ov.get("n"):
        lines.append(f"- 已复盘预测 **{ov['n']}** 条，方向命中率 "
                     f"**{ov['hit_rate']:.0%}**"
                     f"（平均预测 {ov.get('avg_predicted_ret_pct')}%，"
                     f"平均实现 {ov.get('avg_realized_ret_pct')}%）")
    else:
        lines.append("- 暂无已复盘预测")
    if s.get("resolved"):
        hits = sum(r["hit"] for r in s["resolved"])
        lines.append(f"- 本次自动复盘 {len(s['resolved'])} 条，命中 "
                     f"{hits} 条")
    if s.get("pending"):
        # pending = 已到期但尚未复盘（due_forecasts 的口径），不是"未到期"
        lines.append(f"- 待复盘（已到期未复盘）: {s['pending']} 条")
    by_iid = s.get("by_iid") or {}
    if by_iid:
        lines += ["", "## 分标的命中率", "",
                  "| 标的 | 样本 | 命中率 |", "|---|---|---|"]
        for iid, st in sorted(by_iid.items()):
            lines.append(f"| {iid} | {st['n']} | {st['hit_rate']:.0%} |")
    cal = s.get("calibration") or {}
    if cal.get("n"):
        lines += ["", "## 概率校准（预测胜率 vs 实际上涨频率）", "",
                  "| 概率区间 | 样本 | 预测均值 | 实际上涨率 |", "|---|---|---|---|"]
        for b in cal.get("buckets") or []:
            if b["n"]:
                lines.append(f"| {b['bucket']} | {b['n']} "
                             f"| {b['avg_prob']:.0%} "
                             f"| {b['realized_up_rate']:.0%} |")
        lines += ["", "> 校准良好的预测应满足「实际上涨率 ≈ 预测均值」；"
                      "系统性偏离说明概率标定需要修正。"]
    lines += ["", "> gold-advisor 跟踪闭环；历史命中率不代表未来。", ""]
    return "\n".join(lines)
