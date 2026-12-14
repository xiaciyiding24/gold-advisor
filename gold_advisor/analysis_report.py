#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结构化分析报告（analysis_report.py）— v1.4.0 新增核心功能。

独立于原 `report`（Word/PDF/PPT 二进制报告），本模块生成**纯文本**分析报告，
可直接作为回答输出、写入 markdown，或被 MCP 工具返回；不产二进制文件。

报告结构（固定四段 + 元数据）
----------------------------
1. 数据概览   来源 / 质量 / 时间范围 / 行数 / 标的
2. 关键指标   最新价 / 区间收益 / 波动率 / 最大回撤 / 成交量均值
3. 趋势与异常 趋势方向 / 均线关系 / 异常波动点 / 缺口
4. 结论与建议 谨慎表述（非投资建议）+ 数据质量披露 + 失效提示

输出格式（format）
------------------
text      纯文本分节（默认）
table     Markdown 表格（四段各一张表）
chart_description  图表描述文本（不生成图片，规避二进制上传限制）

输入参数
--------
rows/data  行数据（来自 data_acquire.acquire 的 rows，或任意 [{date,close,...}]）
source_type / source / data_quality / as_of  数据溯源（用于数据概览与披露）
instrument 标的 ID；dates/closes 可直接传序列
format     text / table / chart_description
warn_empty 空数据时是否仍返回带"数据不足"占位的结构（默认 True）

触发条件
--------
用户说"生成分析报告 / 数据概览 / 关键指标 / 趋势异常 / 总结建议"，
或已通过"获取数据"拿到数据后要求"出个报告/总结"。常规金价预测仍走
原 analyze + report 流程，本模块可独立调用，不改动原流程。

空数据与异常
------------
空数据返回 ok=False + sections 各段标注"数据不足"，绝不编造指标；
输入非法（如非数值收盘价）时逐行跳过并记录 warnings。
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Optional

SECTIONS = ("数据概览", "关键指标", "趋势与异常", "结论与建议")
FORMATS = ("text", "table", "chart_description")


def _f(v: Any) -> Optional[float]:
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _extract(rows: list) -> tuple:
    """从行列表提取 (dates, closes, vols)；兼容 date/datetime/日期 与 close/收盘。"""
    dates, closes, vols = [], [], []
    for r in rows:
        if not isinstance(r, dict):
            continue
        d = r.get("date") or r.get("datetime") or r.get("日期") or r.get("time")
        c = _f(r.get("close") if r.get("close") is not None else
               r.get("收盘") if r.get("收盘") is not None else r.get("price"))
        if c is not None:
            dates.append(str(d) if d is not None else "")
            closes.append(c)
            v = _f(r.get("vol") or r.get("volume") or r.get("成交量"))
            vols.append(v)
    return dates, closes, vols


def _max_drawdown(closes: list) -> float:
    peak, mdd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        mdd = min(mdd, (c / peak - 1.0) if peak else 0.0)
    return mdd * 100.0


def _trend(closes: list) -> str:
    if len(closes) < 2:
        return "样本不足"
    n = max(3, min(20, len(closes) // 5))
    ma_short = sum(closes[-n:]) / n
    ma_long = sum(closes) / len(closes)
    if ma_short > ma_long * 1.005:
        return "偏强（短期均线高于长期均值）"
    if ma_short < ma_long * 0.995:
        return "偏弱（短期均线低于长期均值）"
    return "震荡（短长期均值接近）"


def _anomalies(rows: list, closes: list) -> list:
    """异常：单日涨跌绝对值 > 2.5 倍波动均值，或相邻日期间隔 > 7 天。"""
    out = []
    if len(closes) >= 3:
        rets = [(closes[i] / closes[i - 1] - 1) * 100 for i in range(1, len(closes))]
        avg = statistics.fmean(abs(x) for x in rets) or 1.0
        for i, x in enumerate(rets):
            if abs(x) > 2.5 * avg and abs(x) >= 1.0:
                out.append(f"第 {i+2} 个交易日涨跌 {x:+.2f}%，显著高于均值")
    dates = [r.get("date") for r in rows if isinstance(r, dict)]
    from datetime import date
    parsed = []
    for d in dates:
        try:
            parsed.append(date.fromisoformat(str(d)[:10]))
        except Exception:  # noqa: BLE001
            pass
    for a, b in zip(parsed, parsed[1:]):
        if (b - a).days > 7:
            out.append(f"{a} → {b} 数据间隔 {(b-a).days} 天，可能存在缺失")
    return out[:10]


def _metrics(dates: list, closes: list, vols: list) -> list:
    if not closes:
        return []
    first, last = closes[0], closes[-1]
    rets = [(closes[i] / closes[i - 1] - 1) * 100 for i in range(1, len(closes))]
    vol = statistics.pstdev(rets) if len(rets) > 1 else 0.0
    rows = [
        ("样本区间", f"{dates[0] if dates else '?'} ~ {dates[-1] if dates else '?'}"),
        ("样本数", len(closes)),
        ("最新值", round(last, 4)),
        ("区间收益", f"{(last / first - 1) * 100:+.2f}%" if first else "不可计算"),
        ("年化波动率", f"{vol * math.sqrt(244):.2f}%"),
        ("最大回撤", f"{_max_drawdown(closes):.2f}%"),
    ]
    if any(v is not None for v in vols):
        av = statistics.fmean(v for v in vols if v is not None)
        rows.append(("成交量均值", round(av, 2)))
    return rows


def build_analysis_report(rows=None, *, data=None, source_type: str = "",
                          source: str = "", data_quality: str = "",
                          as_of: str = "", instrument: str = "",
                          fmt: str = "text", format: str = "",
                          warn_empty: bool = True) -> dict:
    """生成四段式分析报告，返回结构化 dict（含 sections 与 rendered）。

    `format` 为历史别名，与 `fmt` 等价；二者冲突时以 `fmt` 为准。
    """
    fmt = (fmt or format or "text").lower()
    if fmt not in FORMATS:
        return {"ok": False, "error": f"不支持的输出格式 {fmt}（可用：{','.join(FORMATS)}）",
                "sections": {}, "rendered": ""}

    data = rows if rows is not None else data
    data = data if isinstance(data, list) else []
    dates, closes, vols = _extract(data)
    warnings = []
    if len(data) > len(closes):
        warnings.append(f"{len(data) - len(closes)} 行缺少有效收盘价，已跳过")

    q = str(data_quality or "none")
    quality_notes = []
    if q in ("stale", "mock", "none", "local"):
        from gold_advisor.data_prices import quality_warning
        note = quality_warning(q, source)
        if note:
            quality_notes.append(note)

    overview = [
        ("标的", instrument or "未指定"),
        ("数据来源", source or "未指定"),
        ("来源类型", source_type or "未指定"),
        ("数据质量", q),
        ("数据日期", as_of or (dates[-1] if dates else "未知")),
        ("数据行数", len(closes)),
    ]
    metrics = _metrics(dates, closes, vols)
    trend = _trend(closes)
    anomalies = _anomalies(data, closes)
    trend_rows = [("趋势判断", trend),
                  ("异常条目", len(anomalies))]
    trend_rows += [(f"异常{i+1}", t) for i, t in enumerate(anomalies)]

    if not closes:
        conclusions = ["数据不足：未获得有效的收盘价序列，无法形成趋势结论。",
                       "请先使用「获取数据」功能拉取数据，再生成分析报告。"]
    else:
        conclusions = [
            f"基于 {len(closes)} 个有效样本，整体趋势判断为「{trend}」。",
            "以上为量化统计描述，非投资建议；请结合数据质量与失效条件独立判断。",
        ]
        conclusions.extend(quality_notes)
        if warnings:
            conclusions.append("数据清洗提示：" + "；".join(warnings))

    sections = {
        "数据概览": overview,
        "关键指标": metrics or [("状态", "数据不足")],
        "趋势与异常": trend_rows,
        "结论与建议": [("说明", c) for c in conclusions],
    }

    rendered = _render(sections, fmt, instrument, q)
    return {
        "ok": bool(closes),
        "sections": sections,
        "section_order": list(SECTIONS),
        "rendered": rendered,
        "format": fmt,
        "row_count": len(closes),
        "warnings": warnings + quality_notes,
        "empty_reason": "" if closes else ("数据不足：无有效行情行" if warn_empty else ""),
        "meta": {"instrument": instrument, "source": source,
                 "source_type": source_type, "data_quality": q, "as_of": as_of},
    }


def _render(sections: dict, fmt: str, instrument: str, quality: str) -> str:
    title = f"黄金投资分析报告{instrument + ' · ' if instrument else ''}{quality}"
    if fmt == "table":
        out = [f"# {title}", ""]
        for name in SECTIONS:
            out += [f"## {name}", "", "| 项目 | 内容 |", "| --- | --- |"]
            for k, v in sections.get(name, []):
                out.append(f"| {k} | {v} |")
            out.append("")
        return "\n".join(out)

    if fmt == "chart_description":
        out = [f"# {title}（图表描述）", ""]
        out.append(" charts: 净值/价格走势折线图（横轴日期，纵轴收盘价）；"
                   "收益率分布直方图；回撤曲线；成交量柱状图。")
        out.append(" 说明：本格式仅提供图表文字描述，不生成图片文件。")
        out.append("")
        for name in SECTIONS:
            items = sections.get(name, [])
            out.append(f"## {name}")
            out.append("；".join(f"{k}：{v}" for k, v in items))
            out.append("")
        return "\n".join(out)

    out = [f"# {title}", ""]
    for name in SECTIONS:
        out.append(f"## {name}")
        for k, v in sections.get(name, []):
            out.append(f"- {k}：{v}")
        out.append("")
    return "\n".join(out)
