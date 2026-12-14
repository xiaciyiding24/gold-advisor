#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Word 导出器（reports_word.py）—— python-docx

中文防乱码：逐 run 写 w:eastAsia（fonts.set_docx_run_font）+
Normal 样式兜底；图表 add_picture 固定宽 15.5cm。
逐块异常隔离：单张坏图只丢该图，不中断整份导出；
产物先写 .tmp 再 os.replace 原子落盘（不留半截 .docx）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from gold_advisor.reports_fonts import set_docx_run_font, setup_docx_document

IMG_WIDTH_CM = 15.5

#: 块级失败占位文案
PLACEHOLDER_TEXT = "[本节内容渲染失败，已跳过]"
IMAGE_PLACEHOLDER_TEXT = "[图片渲染失败，已跳过]"


def _atomic_save(path: Path, writer) -> None:
    """先写 <name>.tmp 再 os.replace 原子落盘；失败清理 tmp（不留半截产物）。"""
    tmp = path.with_name(path.name + ".tmp")
    try:
        writer(str(tmp))
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _add_runs(p, text: str, size: float = None, bold: bool = None,
              color=None):
    run = p.add_run(text)
    set_docx_run_font(run, size_pt=size, bold=bold, color=color)
    return run


def export(doc_ir: dict, out_path: Path) -> Path:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    d = docx.Document()
    setup_docx_document(d)

    # 封面
    t = d.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_runs(t, doc_ir["title"], size=22, bold=True)
    s = d.add_paragraph()
    s.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_runs(s, doc_ir.get("subtitle", ""), size=11,
              color=RGBColor(0x60, 0x60, 0x60))
    d.add_paragraph()

    for blk in doc_ir.get("blocks", []):
        kind = blk.get("type")
        try:
            if kind == "h1":
                p = d.add_heading(level=1)
                _add_runs(p, blk["text"], size=15, bold=True)
            elif kind == "h2":
                p = d.add_heading(level=2)
                _add_runs(p, blk["text"], size=13, bold=True)
            elif kind == "p":
                _add_runs(d.add_paragraph(), blk["text"], size=12)
            elif kind == "quote":
                p = d.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.6)
                _add_runs(p, blk["text"], size=11.5, bold=True,
                          color=RGBColor(0x8B, 0x69, 0x14))
            elif kind == "bullets":
                for item in blk.get("items", []):
                    _add_runs(d.add_paragraph(style="List Bullet"), item,
                              size=11.5)
            elif kind == "kv":
                for k, v in blk.get("items", []):
                    p = d.add_paragraph()
                    _add_runs(p, f"{k}: ", size=11.5, bold=True)
                    _add_runs(p, str(v), size=11.5)
            elif kind == "table":
                _add_table(d, blk)
            elif kind == "image":
                path = blk.get("path")
                if path and Path(path).exists():
                    # add_picture 内部会解码图片：坏图在此抛错，
                    # 由块级 except 兜住（否则整份导出归零）。
                    d.add_picture(str(path), width=Cm(IMG_WIDTH_CM))
                    d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap = blk.get("caption")
                    if cap:
                        p = d.add_paragraph()
                        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        _add_runs(p, cap, size=9.5,
                                  color=RGBColor(0x70, 0x70, 0x70))
            elif kind == "pagebreak":
                d.add_page_break()
        except Exception as e:  # noqa: BLE001 单块失败隔离
            print(f"[word] 跳过块 {kind}: {e}", file=sys.stderr)
            ph = IMAGE_PLACEHOLDER_TEXT if kind == "image" \
                else PLACEHOLDER_TEXT
            _add_runs(d.add_paragraph(), ph, size=11.5,
                      color=RGBColor(0x70, 0x70, 0x70))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_save(out_path, d.save)
    return out_path


def _add_table(d, blk: dict) -> None:
    from docx.shared import Pt as DPt
    header = blk.get("header") or []
    rows = blk.get("rows") or []
    table = d.add_table(rows=1 + len(rows), cols=len(header))
    table.style = "Light Grid Accent 4"
    try:
        for j, h in enumerate(header):
            cell = table.cell(0, j)
            cell.text = ""
            _add_runs(cell.paragraphs[0], str(h), size=10, bold=True)
        for i, row in enumerate(rows, start=1):
            for j, val in enumerate(row[:len(header)]):
                cell = table.cell(i, j)
                cell.text = ""
                _add_runs(cell.paragraphs[0], str(val), size=10)
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.size = DPt(10)
    except Exception:
        pass  # 样式细节失败不拖垮导出
    note = blk.get("note")
    if note:
        from gold_advisor.reports_fonts import set_docx_run_font
        p = d.add_paragraph()
        set_docx_run_font(p.add_run("注: " + note), size_pt=9)
