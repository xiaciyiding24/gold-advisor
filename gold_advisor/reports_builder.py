#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""报告构建总入口（reports_builder.py）

pipeline 分析 → 图表 → 文档IR → 三端导出。
格式间内容一致（同一 IR），图表单图失败隔离。
数据准备阶段（行情/长史/央行购金）同样隔离：任一环节失败只丢该部分，
不拖垮整份报告。图表中间产物导出后清理，报告文件原子落盘。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from gold_advisor import config, instruments as inst
from gold_advisor.data_long_history import analyze_span
from gold_advisor.factors_central_bank import load_purchases
from gold_advisor.pipeline import analyze_batch
from gold_advisor import reports_charts as charts
from gold_advisor import reports_document as document
from gold_advisor import reports_pdf as pdf
from gold_advisor import reports_ppt as ppt
from gold_advisor import reports_word as word

EXPORTERS = {"word": word.export, "pdf": pdf.export, "ppt": ppt.export}
EXTS = {"word": "docx", "pdf": "pdf", "ppt": "pptx"}


def _safe_data(label: str, fn, default=None):
    """数据准备步骤的异常隔离：失败只丢该部分，不让整份报告失败。"""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 单环节失败隔离
        print(f"[report] 数据准备失败（{label}: {e}）→ 该部分已跳过",
              file=sys.stderr)
        return default


def _sanitize_chart(path):
    """校验图表 PNG：损坏/半截文件删除并返回 None（坏图不进报告）。"""
    if not path:
        return None
    p = Path(path)
    try:
        from PIL import Image as PILImage
        with PILImage.open(p) as im:
            im.load()      # 完整解码：截断/0 字节文件在此抛错
        return path
    except Exception as e:  # noqa: BLE001
        print(f"[report] 丢弃损坏图表 {p}: {e}", file=sys.stderr)
        try:
            p.unlink()
        except OSError:
            pass
        return None


def _cleanup_charts(out_path: Path, chart_paths: List[str]) -> None:
    """清理本次生成的图表中间产物（输出目录不留 PNG）。"""
    for p in chart_paths:
        if not p:
            continue
        try:
            Path(p).unlink()
        except OSError:
            pass
    charts_dir = out_path / charts.CHART_DIR_NAME
    try:
        if charts_dir.is_dir() and not any(charts_dir.iterdir()):
            charts_dir.rmdir()
    except OSError:
        pass


def _fallback_ir(results: dict, depth: str, err: Exception) -> dict:
    """文档层构建失败时的兜底 IR：保住核心结论，其余章节标注跳过。"""
    from gold_advisor.reports_document import DISCLAIMER_SHORT
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    fcs = [fc for fc in (results or {}).values() if fc.get("ok")]
    ids = "、".join(fc.get("iid", "") for fc in fcs) or "无有效标的"
    blocks = [{"type": "h1", "text": "一、核心结论"}]
    for fc in fcs:
        blocks.append({"type": "p", "text": (
            f"{fc.get('name')}（{fc.get('iid')}）现价 {fc.get('spot')} "
            f"{fc.get('currency', '')}；八因子 {fc.get('factor_total'):+} "
            f"（{fc.get('factor_signal')}）；置信度 {fc.get('confidence', '—')}。")})
    if not fcs:
        blocks.append({"type": "p", "text": "本次分析未获得有效数据。"})
    blocks.append({"type": "p", "text": f"[部分章节渲染失败，已跳过: {err}]"})
    blocks.append({"type": "p", "text": DISCLAIMER_SHORT})
    return {
        "title": f"黄金投资分析报告（{ids}）",
        "subtitle": f"gold-advisor ｜ 深度: {depth} ｜ 生成时间 {now}（简版兜底）",
        "generated_at": now,
        "depth": depth,
        "blocks": blocks,
    }


def build_report(fmt: str = "word",
                 depth: Optional[str] = None,
                 instruments: Optional[List[str]] = None,
                 horizons: Optional[List[str]] = None,
                 out_dir: str = "",
                 include_charts: bool = True,
                 mc_paths: Optional[int] = None,
                 pm_views: Optional[dict] = None,
                 **kwargs) -> List[Path]:
    """生成一份报告，返回产物路径列表（单元素）。

    Args:
        fmt: word / pdf / ppt（`format` 为等价别名，兼容旧调用）
        depth: quick / standard / deep（默认取 config report.depth）
        pm_views: {iid: pm_view} 透传判断层
    """
    # `format` 是 Python 内置名，历史上调用方用过；这里显式兼容，
    # 避免调用方一改名就 TypeError（曾导致 CLI report 100% 崩溃）。
    alias = kwargs.pop("format", None)
    if alias is not None:
        fmt = alias
    if kwargs:
        raise TypeError(f"build_report() 不支持的参数: {sorted(kwargs)}")
    if fmt not in EXPORTERS:
        raise ValueError(f"未知格式: {fmt}（可选 {list(EXPORTERS)}）")
    depth = depth or config.load_config().get("report", {}).get("depth",
                                                                "standard")
    if depth not in ("quick", "standard", "deep"):
        depth = "standard"
    instruments = instruments or [i["id"] for i in
                                  inst.list_instruments()]
    pm_views = pm_views or {}

    results = analyze_batch(instruments, horizons=horizons,
                            mc_paths=mc_paths, pm_views=pm_views or None)

    # 输出目录（默认用户目录，防二进制入包）
    if out_dir:
        out_path = Path(out_dir)
        if not out_path.is_absolute():
            out_path = Path.cwd() / out_path
    else:
        out_path = config.resolve_output_dir()
    config.assert_output_path_allowed(out_path)
    out_path.mkdir(parents=True, exist_ok=True)

    # ── 图表（单图失败隔离 + 数据准备失败隔离）──
    chart_map = {}
    if include_charts:
        def _chart(fn, *args, **kwargs):
            """画图 + 校验产物（坏图删除并置空，不进报告）。"""
            return _sanitize_chart(charts.safe_chart(fn, *args, **kwargs))

        main_iid = next((iid for iid, fc in results.items() if fc.get("ok")),
                        None)
        if main_iid:
            fc = results[main_iid]
            from gold_advisor.data_prices import fetch_history
            rows = _safe_data(
                f"fetch_history({main_iid})",
                lambda: fetch_history(main_iid, days=250).get("rows") or [],
                [])
            chart_map["factor_bars"] = _chart(
                charts.chart_factor_bars,
                {"factors": fc.get("factor_detail", []),
                 "total": fc.get("factor_total")},
                f"八因子仪表盘（{main_iid}）", out_path, "factor_bars")
            chart_map[f"fan_{main_iid}"] = _chart(
                charts.chart_forecast_fan, fc,
                f"{fc.get('name')} 分周期预测", out_path,
                f"fan_{main_iid}")
            if depth == "deep":
                chart_map[f"price_{main_iid}"] = _chart(
                    charts.chart_price_trend, rows,
                    f"{fc.get('name')} 近期走势（{fc.get('currency')}）",
                    out_path, f"price_{main_iid}")
        if depth in ("standard", "deep"):
            span = _safe_data('analyze_span("200y")',
                              lambda: analyze_span("200y"), None)
            if span:
                chart_map["long_history"] = _chart(
                    charts.chart_long_history, span, "黄金200年长史",
                    out_path, "long_history")
        if depth == "deep":
            purchases = _safe_data("load_purchases()", load_purchases, []) or []
            chart_map["central_bank"] = _chart(
                charts.chart_central_bank, purchases[-15:],
                "世界央行年度净购金（吨）", out_path, "central_bank")

    # ── 文档 IR ──
    try:
        doc_ir = document.build_document(results, depth=depth,
                                         charts=chart_map)
    except Exception as e:  # noqa: BLE001 文档层兜底：不出报告比出半份更糟
        print(f"[report] 文档 IR 构建失败（{e}）→ 输出兜底简版",
              file=sys.stderr)
        doc_ir = _fallback_ir(results, depth, e)

    # ── 导出 ──
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    ids = "_".join(iid for iid in instruments)[:40].replace(",", "_")
    fname = (f"{config.load_config().get('output', {}).get('filename_prefix', 'gold_report')}"
             f"_{ids}_{depth}_{ts}.{EXTS[fmt]}")
    out_file = out_path / fname
    try:
        EXPORTERS[fmt](doc_ir, out_file)
    finally:
        # 图表只是中间产物：导出结束即清理（成功/失败都不留在输出目录）
        _cleanup_charts(out_path, [v for v in chart_map.values() if v])

    meta = {"report": {"file": str(out_file), "format": fmt,
                       "depth": depth, "instruments": instruments,
                       "generated_at": doc_ir["generated_at"]}}
    try:
        meta_path = out_path / f"{out_file.stem}.meta.json"
        meta_tmp = meta_path.with_name(meta_path.name + ".tmp")
        meta_tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                            encoding="utf-8")
        os.replace(str(meta_tmp), str(meta_path))
    except OSError:
        pass
    return [out_file]
