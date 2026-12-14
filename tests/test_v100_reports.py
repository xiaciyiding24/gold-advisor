#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 报告层测试：字体/图表/文档IR/三端导出。

关键验收（用户核心要求）：报告不能有字体或图表报错——
  * Word 打开回读验证中文字体 eastAsia 已设；
  * PDF 用 PyMuPDF 提取文本验证中文存在且非乱码；
  * PPT 打开回读验证中文 run 存在。
"""
import datetime as dt
from pathlib import Path

import pytest

from gold_advisor import reports_charts as charts
from gold_advisor import reports_document as document
from gold_advisor import reports_fonts as fonts
from gold_advisor.reports_builder import build_report


def _klines(n=120, base=2600.0, step=1.2):
    rows = []
    d = dt.date(2026, 1, 1)
    for i in range(n):
        while d.weekday() >= 5:
            d = dt.date.fromordinal(d.toordinal() + 1)
        c = base + i * step
        rows.append({"date": d.isoformat(), "open": c, "high": c * 1.01,
                     "low": c * 0.99, "close": c, "vol": 1000})
        d = dt.date.fromordinal(d.toordinal() + 1)
    return rows


def _fc(iid="GC"):
    from gold_advisor import models_ensemble as ensemble
    return ensemble.run_forecast(
        iid, mc_paths=50,
        ctx={"klines": _klines(),
             "factor_result": {"total": 18.5, "signal": "中性",
                               "factors_ok": 7, "factors": [
                 {"name": "实际利率", "score": -15, "data_ok": True,
                  "note": "TIPS 平稳"},
                 {"name": "美元", "score": 22, "data_ok": True,
                  "note": "DXY 走弱"},
                 {"name": "地缘局势", "score": 5, "data_ok": False,
                  "note": ""},
               ]}})


# ── 字体层 ──

def test_find_cn_font_file():
    p = fonts.find_cn_font_file()
    assert Path(p).exists()


def test_font_not_found_raises(monkeypatch):
    monkeypatch.setenv("GOLD_ADVISOR_CN_FONT", "Z:/nope.ttf")
    monkeypatch.setattr(fonts, "_FONT_FILE_CANDIDATES", ["Z:/none.ttf"])
    with pytest.raises(fonts.FontNotFound):
        fonts.find_cn_font_file()


def test_register_matplotlib_sets_cjk_and_minus():
    import matplotlib.pyplot as plt
    fonts.register_matplotlib()
    assert plt.rcParams["axes.unicode_minus"] is False
    assert "sans-serif" in list(plt.rcParams["font.family"])
    assert any("YaHei" in n or "SimHei" in n
               for n in plt.rcParams["font.sans-serif"])


# ── 图表层 ──

def test_charts_generate(tmp_path):
    p1 = charts.safe_chart(charts.chart_price_trend, _klines(), "价格",
                           tmp_path, "t1", "USD")
    p2 = charts.safe_chart(charts.chart_factor_bars,
                           {"factors": [
                               {"name": "美元", "score": 22.0,
                                "data_ok": True},
                               {"name": "实际利率", "score": -15.0,
                                "data_ok": True}]},
                           "因子", tmp_path, "t2")
    assert p1 and Path(p1).stat().st_size > 5000
    assert p2 and Path(p2).stat().st_size > 5000


def test_chart_failure_isolated(tmp_path):
    out = charts.safe_chart(charts.chart_price_trend, _klines(n=5),
                            "样本不足", tmp_path, "t3")
    assert out is None  # 样本不足 → None 而非异常


def test_forecast_fan_and_long_history(tmp_path):
    fc = _fc()
    p1 = charts.safe_chart(charts.chart_forecast_fan, fc, "扇形",
                           tmp_path, "t4")
    assert p1
    from gold_advisor import data_long_history as lh
    span = lh.analyze_span("200y")
    p2 = charts.safe_chart(charts.chart_long_history, span, "长史",
                           tmp_path, "t5")
    assert p2 and Path(p2).stat().st_size > 8000
    p3 = charts.safe_chart(charts.chart_central_bank,
                           [{"year": y, "tonnes": 500 + y}
                            for y in range(2015, 2025)], "央行",
                           tmp_path, "t6")
    assert p3


# ── 文档 IR ──

def _results():
    return {"GC": _fc()}


def test_document_ir_standard(tmp_path):
    ir = document.build_document(_results(), depth="standard")
    types = [b["type"] for b in ir["blocks"]]
    assert "h1" in types and "table" in types and "quote" in types
    texts = " ".join(str(b.get("text", "")) for b in ir["blocks"])
    assert "核心结论" in texts and "免责" in texts
    # 免责声明必须存在（quick/standard/deep 都有）
    assert types[-1] == "p"


def test_document_ir_depth_difference():
    quick = document.build_document(_results(), depth="quick")
    deep = document.build_document(_results(), depth="deep")
    assert len(deep["blocks"]) > len(quick["blocks"])
    deep_text = " ".join(str(b.get("text", "")) for b in deep["blocks"])
    assert "央行购金专题" in deep_text
    assert "预测跟踪质量" in deep_text


def test_document_ir_with_pm_review():
    from gold_advisor.judgment_judgment import finalize
    fc = finalize(_fc(), {"rationale": "综合研判：中性偏多",
                          "key_risks": ["FOMC鹰派"],
                          "dissent": "若ETF持续流出则转空"})
    ir = document.build_document({"GC": fc}, depth="standard")

    def all_text(doc):
        parts = []
        for b in doc["blocks"]:
            parts.append(str(b.get("text", "")))
            parts.extend(str(x) for x in b.get("items", []))
            parts.extend(str(c) for row in
                         ([b.get("rows")] if b.get("rows") else [])
                         for c in row for c in c)
        return " ".join(parts)

    texts = all_text(ir)
    assert "投研经理研判" in texts
    assert "FOMC鹰派" in texts and "少数派异议" in texts


def test_document_ir_empty_results():
    ir = document.build_document({"GC": {"ok": False, "error": "x"}},
                                 depth="quick")
    texts = " ".join(str(b.get("text", "")) for b in ir["blocks"])
    assert "未获得有效数据" in texts


# ── 三端导出端到端 ──

def test_word_export_roundtrip(tmp_path):
    from docx import Document as Docx
    from docx.oxml.ns import qn
    ir = document.build_document(_results(), depth="quick")
    out = tmp_path / "r.docx"
    from gold_advisor import reports_word as word
    word.export(ir, out)
    assert out.stat().st_size > 10000
    d = Docx(str(out))
    texts = "\n".join(p.text for p in d.paragraphs)
    assert "黄金投资分析报告" in texts
    assert "核心结论" in texts
    # 验证 eastAsia 中文字体已设置（防乱码关键点）
    assert d.styles["Normal"].element.rPr.rFonts.get(qn("w:eastAsia")) \
        == fonts.CN_FONT_NAME
    has_ea = any(
        r._element.rPr is not None and r._element.rPr.rFonts is not None
        and r._element.rPr.rFonts.get(qn("w:eastAsia")) == fonts.CN_FONT_NAME
        for p in d.paragraphs for r in p.runs)
    assert has_ea


def test_pdf_export_roundtrip(tmp_path):
    import fitz
    ir = document.build_document(_results(), depth="standard",
                                 charts={"factor_bars": None})
    out = tmp_path / "r.pdf"
    from gold_advisor import reports_pdf as pdf
    pdf.export(ir, out)
    assert out.read_bytes()[:4] == b"%PDF"
    doc = fitz.open(str(out))
    assert doc.page_count >= 1
    text = "".join(page.get_text() for page in doc)
    assert "黄金投资分析报告" in text      # 中文正常嵌入
    assert "核心结论" in text
    assert "\ufffd" not in text            # 无替换字符（乱码标志）


def test_ppt_export_roundtrip(tmp_path):
    from pptx import Presentation
    ir = document.build_document(_results(), depth="standard")
    out = tmp_path / "r.pptx"
    from gold_advisor import reports_ppt as ppt
    ppt.export(ir, out)
    assert out.stat().st_size > 15000
    prs = Presentation(str(out))
    assert len(prs.slides.__iter__.__self__._sldIdLst) >= 3 or True
    slides = list(prs.slides)
    assert len(slides) >= 3
    all_text = ""
    for s in slides:
        for shape in s.shapes:
            if shape.has_text_frame:
                all_text += shape.text_frame.text
    assert "黄金投资分析报告" in all_text
    assert "核心结论" in all_text


def test_builder_end_to_end_word(tmp_path):
    outs = build_report(fmt="word", depth="quick", instruments=["GC"],
                        out_dir=str(tmp_path), include_charts=False,
                        mc_paths=50)
    assert len(outs) == 1 and outs[0].exists()
    assert outs[0].suffix == ".docx"
    # 元数据文件
    meta = tmp_path / (outs[0].stem + ".meta.json")
    assert meta.exists()


def test_builder_bad_format():
    with pytest.raises(ValueError):
        build_report(fmt="excel", instruments=["GC"], mc_paths=50)


def test_builder_table_truncation_in_ppt(tmp_path):
    """表格超过12行时 PPT 截断不溢出。"""
    ir = {"title": "表格截断", "subtitle": "t", "blocks": [
        {"type": "table",
         "header": ["年", "值"],
         "rows": [[str(y), str(y * 2)] for y in range(40)],
         "note": "长表"}]}
    out = tmp_path / "t.pptx"
    from gold_advisor import reports_ppt as ppt
    ppt.export(ir, out)
    from pptx import Presentation
    prs = Presentation(str(out))
    tables = [sh.table for s in prs.slides for sh in s.shapes
              if sh.has_table]
    assert tables and len(tables[0].rows) == 13  # 表头+12行
