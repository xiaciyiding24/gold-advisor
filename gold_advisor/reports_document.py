#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一文档 IR（reports_document.py）

三种格式（Word/PDF/PPT）消费同一中间表示，保证内容一致。
块类型: h1 / h2 / p / quote / bullets / kv / table / image / pagebreak
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from gold_advisor import VERSION
from gold_advisor.data_long_history import REGIMES, analyze_span, regimes_summary
from gold_advisor.factors_central_bank import load_purchases
from gold_advisor import kb_forecast_store as forecast_store
from gold_advisor.models_horizons import ORDER, ZH

DISCLAIMER_SHORT = ("本报告由 gold-advisor 量化引擎生成并经投研经理框架研判，"
                    "所有预测为概率参考而非投资建议；数据来自免费公开渠道，"
                    "可能存在延迟。详见免责声明附录。")

DIRECTION_ZH = {"up": "看多", "down": "看空", "neutral": "中性"}
CONF_MAP = {"up": "↑", "down": "↓", "neutral": "→"}


def _blk(t: str, **kw) -> dict:
    return {"type": t, **kw}


def _fmt_pct(v) -> str:
    return f"{v:+.2f}%" if isinstance(v, (int, float)) else "—"


def _summary_line(fc: dict) -> str:
    h1m = fc.get("horizons", {}).get("1m") or {}
    inv = fc.get("invalidation") or {}
    s = (f"{fc.get('name')}（{fc.get('iid')}）现价 {fc.get('spot')} "
         f"{fc.get('currency', '')}；八因子 {fc.get('factor_total'):+} "
         f"（{fc.get('factor_signal')}）；")
    if h1m:
        s += (f"未来1个月方向{DIRECTION_ZH.get(h1m.get('direction'), '—')}"
              f"（胜率 {h1m.get('prob_up', 0):.0%}），预期 "
              f"{_fmt_pct(h1m.get('expected_ret_pct'))}，"
              f"P10~P90 [{_fmt_pct(h1m.get('p10_pct'))} ~ "
              f"{_fmt_pct(h1m.get('p90_pct'))}]；")
    s += f"置信度 {fc.get('confidence', '—')}"
    if inv.get("level"):
        s += f"；失效位 {inv['level']}"
    if fc.get("judged"):
        s += "；含投研经理研判"
    return s + "。"


def _forecast_table(fc: dict) -> dict:
    header = ["周期", "方向", "预期", "P10", "P50", "P90", "胜率", "目标区间"]
    rows = []
    for h in ORDER:
        hd = fc.get("horizons", {}).get(h)
        if not hd:
            continue
        tr = hd.get("target_range") or [None, None]
        rows.append([
            hd.get("zh", h),
            f"{DIRECTION_ZH.get(hd.get('direction'), '—')}"
            f"{CONF_MAP.get(hd.get('direction'), '')}",
            _fmt_pct(hd.get("expected_ret_pct")),
            _fmt_pct(hd.get("p10_pct")), _fmt_pct(hd.get("p50_pct")),
            _fmt_pct(hd.get("p90_pct")),
            f"{hd.get('prob_up', 0):.0%}",
            f"{tr[0]} ~ {tr[1]}" if tr[0] else "—",
        ])
    return _blk("table", header=header, rows=rows,
                note="P10/P90 为80%置信区间边界；胜率=量化上涨概率"
                     "（含投研经理修正）")


def _factor_table(factor_result: dict) -> dict:
    header = ["因子", "评分", "状态", "解读"]
    rows = []
    for f in (factor_result or {}).get("factors", []):
        rows.append([
            f.get("name", ""),
            f"{f.get('score', 0):+}",
            "✓" if f.get("data_ok") else "✗ 缺数据",
            (f.get("note") or "")[:60],
        ])
    return _blk("table", header=header, rows=rows,
                note=f"总分 {(factor_result or {}).get('total', 0):+} → "
                     f"{(factor_result or {}).get('signal', '中性')}"
                     f"（数据覆盖 {(factor_result or {}).get('data_coverage', 0):.0%}）")


def build_document(results: dict, depth: str = "standard",
                   title: str = "", history_span: str = "200y",
                   charts: Optional[dict] = None) -> dict:
    """分析结果 → 文档 IR。

    Args:
        results: {iid: fc}（pipeline.analyze_batch 输出）
        depth: quick / standard / deep
        charts: {chart_key: png路径}
    """
    charts = charts or {}
    fcs = [fc for fc in results.values() if fc.get("ok")]
    main = fcs[0] if fcs else None
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    ids = "、".join(fc.get("iid", "") for fc in fcs) or "无有效标的"
    doc = {
        "title": title or f"黄金投资分析报告（{ids}）",
        "subtitle": (f"gold-advisor v{VERSION} ｜ 深度: "
                     f"{'简版' if depth == 'quick' else '深度' if depth == 'deep' else '标准'}"
                     f" ｜ 生成时间 {date_str}"),
        "generated_at": date_str,
        "depth": depth,
        "blocks": [],
    }
    b = doc["blocks"]

    # ── 摘要 ──
    b.append(_blk("h1", text="一、核心结论"))
    # 数据质量披露：低于 live 必须在结论之前显著提示——
    # 样例假数据的结论不可用于投资决策，不能让它藏在附录里
    degraded = [fc for fc in fcs
                if (fc.get("data_quality") or "none") != "live"]
    for fc in degraded:
        try:
            from gold_advisor.data_prices import quality_warning
            warn = quality_warning(fc.get("data_quality"),
                                   fc.get("data_source", ""))
        except Exception:  # noqa: BLE001 披露失败不阻断报告
            warn = ""
        q = fc.get("data_quality")
        b.append(_blk("p", text=(
            f"⚠ 数据质量提示 — {fc.get('name', fc.get('iid'))}："
            f"{q}（来源 {fc.get('data_source', '?')}，数据日 "
            f"{fc.get('as_of', '?')}）。"
            + (warn or "该数据非实时行情，结论请谨慎参考。"))))
    for fc in fcs:
        b.append(_blk("quote", text=_summary_line(fc)))
    if not fcs:
        b.append(_blk("p", text="本次分析未获得有效数据，请检查网络后重试。"))

    # ── 市场快照 ──
    b.append(_blk("h1", text="二、市场快照"))
    snap_rows = []
    for fc in fcs:
        snap_rows.append([fc.get("name", ""), fc.get("iid", ""),
                          str(fc.get("spot", "—")), fc.get("currency", ""),
                          fc.get("as_of", "—"),
                          str(fc.get("data_quality", "—")),
                          f"{fc.get('models_ok', 0)}/4",
                          fc.get("confidence", "—")])
    b.append(_blk("table",
                  header=["标的", "代码", "现价", "币种", "数据日",
                          "数据质量", "模型可用", "置信度"],
                  rows=snap_rows))

    # ── 因子仪表盘 ──
    if main:
        b.append(_blk("h1", text="三、八因子仪表盘（主标的 "
                      f"{main.get('iid')}）"))
        fr = {"factors": main.get("factor_detail") or [],
              "total": main.get("factor_total"),
              "signal": main.get("factor_signal"),
              "data_coverage": (main.get("factors_ok") or 0) / 8.0}
        b.append(_factor_table(fr))
        if charts.get("factor_bars"):
            b.append(_blk("image", path=charts["factor_bars"],
                          caption="八因子评分（正=利多黄金）"))

    # ── 分标的预测 ──
    sec_no = 4
    for fc in fcs:
        b.append(_blk("h1", text=f"{_cn_num(sec_no)}、{fc.get('name')}"
                      f"（{fc.get('iid')}）预测明细"))
        sec_no += 1
        b.append(_blk("p", text=_factor_summary_text(fc)))
        b.append(_forecast_table(fc))
        if charts.get(f"fan_{fc.get('iid')}"):
            b.append(_blk("image", path=charts[f"fan_{fc.get('iid')}"],
                          caption="分周期预测扇形（P10~P90）"))
        inv = fc.get("invalidation") or {}
        if inv.get("level"):
            b.append(_blk("p", text=f"失效位: {inv['level']}——{inv.get('note', '')}"))
        pm = fc.get("pm_review")
        if pm:
            b.append(_blk("h2", text="投研经理研判"))
            b.append(_blk("p", text=pm.get("rationale", "")))
            if pm.get("key_risks"):
                b.append(_blk("bullets",
                              items=["风险: " + r for r in pm["key_risks"]]))
            if pm.get("dissent"):
                b.append(_blk("p", text=f"少数派异议: {pm['dissent']}"))
        if fc.get("proxy_note"):
            b.append(_blk("p", text=f"口径说明: {fc['proxy_note']}"))

    if depth == "quick":
        b += _disclaimer_blocks()
        return doc

    # ── 长史背景（standard+）──
    b.append(_blk("h1", text=f"{_cn_num(sec_no)}、200年长史背景"))
    sec_no += 1
    span = analyze_span(history_span)
    if "error" not in span:
        b.append(_blk("p", text=(
            f"{span['start']['date']} → {span['end']['date']}（约 "
            f"{span['years']:.0f} 年）：名义 {span['total_chg_pct']:+,.1f}%"
            f"（CAGR {span['cagr_pct']:+.2f}%/年），"
            f"最大回撤 {span['max_drawdown_pct']:.1f}%"
            + (f"；通胀调整后 {span['real_total_chg_pct']:+,.1f}%"
               if span.get("real_total_chg_pct") is not None else ""))))
        if span.get("fixed_price_warning"):
            b.append(_blk("quote", text="⚠ " + span["fixed_price_warning"]))
        if charts.get("long_history"):
            b.append(_blk("image", path=charts["long_history"],
                          caption="黄金长期价格（对数轴，含时代分割）"))
        rs = regimes_summary()
        reg_rows = [[meta.get("name"), meta.get("span"),
                     str(meta.get("data_points", 0)),
                     f"{meta.get('total_chg_pct', 0):+,.1f}%",
                     (f"{meta.get('real_total_chg_pct'):+,.1f}%"
                      if meta.get("real_total_chg_pct") is not None else "—")]
                    for meta in rs.values()]
        b.append(_blk("table",
                      header=["时代", "区间", "样本", "名义涨跌", "实际涨跌"],
                      rows=reg_rows,
                      note="实际=美国CPI通胀调整；1971年前为官方定价时代"))
    else:
        b.append(_blk("p", text="长史数据集缺失（可重跑 scripts/build_long_history.py）"))

    if depth == "standard":
        b += _disclaimer_blocks()
        return doc

    # ── deep: 央行购金专题 + 每标的价格图 + 跟踪质量 ──
    b.append(_blk("h1", text=f"{_cn_num(sec_no)}、央行购金专题"))
    sec_no += 1
    purchases = load_purchases()
    if purchases:
        tail = purchases[-15:]
        b.append(_blk("table",
                      header=["年份", "净购金(吨)"],
                      rows=[[str(p["year"]), f"{p['tonnes']:.0f}"]
                            for p in tail],
                      note="WGC口径；2022-2024为千吨级购金周期"))
        if charts.get("central_bank"):
            b.append(_blk("image", path=charts["central_bank"],
                          caption="世界央行年度净购金（吨）"))
    for fc in fcs:
        if charts.get(f"price_{fc.get('iid')}"):
            b.append(_blk("image", path=charts[f"price_{fc.get('iid')}"],
                          caption=f"{fc.get('name')} 近期走势"))
            b.append(_blk("pagebreak"))

    b.append(_blk("h1", text=f"{_cn_num(sec_no)}、预测跟踪质量"))
    sec_no += 1
    stats = _hit_stats_safe()
    if stats and stats.get("n"):
        b.append(_blk("p", text=(
            f"历史已复盘预测 {stats['n']} 条，方向命中率 "
            f"{stats['hit_rate']:.0%}；平均预测 "
            f"{_fmt_pct(stats.get('avg_predicted_ret_pct'))}，"
            f"平均实现 {_fmt_pct(stats.get('avg_realized_ret_pct'))}。")))
        rows = [[ZH.get(h, h), str(v.get("n")),
                 f"{v.get('hit_rate'):.0%}" if v.get("hit_rate") is not None else "—"]
                for h, v in (stats.get("by_horizon") or {}).items()]
        if rows:
            b.append(_blk("table", header=["周期", "样本", "命中率"], rows=rows))
    else:
        b.append(_blk("p", text="暂无已复盘预测存证（跑 analyze 后随时间推移积累，"
                               "到期后用 track --resolve 复盘）。"))

    b += _disclaimer_blocks()
    return doc


def _factor_summary_text(fc: dict) -> str:
    pm = fc.get("pm_review") or {}
    txt = (f"八因子总分 {fc.get('factor_total', 0):+}"
           f"（{fc.get('factor_signal', '—')}，{fc.get('factors_ok', 0)}/8 "
           f"因子有效），模型可用 {fc.get('models_ok', 0)}/4，"
           f"置信度 {fc.get('confidence', '—')}。")
    if pm.get("rationale"):
        txt += f" 投研经理: {pm['rationale']}"
    return txt


def _hit_stats_safe():
    try:
        return forecast_store.hit_stats()
    except Exception:  # noqa: BLE001
        return None


def _disclaimer_blocks() -> list:
    return [
        _blk("pagebreak"),
        _blk("h1", text="附录：数据源与免责声明"),
        _blk("bullets", items=[
            "数据源: 东财push2/yfinance/akshare/FRED/SPDR官方持仓/GPR指数/"
            "随包200年长史CSV（详见 references/data-sources.md）",
            "1971年前金价为官方定价（金本位/布雷顿森林），不构成统计预测依据",
            "纸黄金为 XAU×USDCNY 代理口径（各行已停新开办）",
            "预测输出为概率分布参考，非收益承诺；历史命中率不代表未来",
        ]),
        _blk("p", text=DISCLAIMER_SHORT),
    ]


def _cn_num(n: int) -> str:
    digits = "一二三四五六七八九十"
    if n <= 10:
        return digits[n - 1] if n < 10 else "十"
    if n < 20:
        return "十" + digits[n - 11]
    return str(n)
