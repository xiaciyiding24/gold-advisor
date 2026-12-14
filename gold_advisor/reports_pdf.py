#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PDF 导出器（reports_pdf.py）—— reportlab platypus

中文：优先内嵌 msyh.ttc；找不到时降级到 reportlab 内置 CID 字体
'STSong-Light'（仍能出中文，绝不因缺字体中断整份 PDF）；
文本 XML escape；图片按宽高比嵌入（先快照进内存，坏图不拖垮导出）；
产物先写 .tmp 再 os.replace 原子落盘（不留半截 PDF）。
"""
from __future__ import annotations

import os
import sys
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from gold_advisor.reports_fonts import register_pdf_font

IMG_WIDTH = 460  # pt，A4 可用宽约 490


def _esc(s: str) -> str:
    return escape(str(s))


def _atomic_write(path: Path, data: bytes) -> None:
    """先写 <name>.tmp 再 os.replace 原子落盘；失败清理 tmp（不留半截产物）。"""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _image_snapshot(path) -> tuple:
    """读图并完整解码 → (bytes, w, h)；图片损坏/截断时抛异常由调用方隔离。"""
    from PIL import Image as PILImage
    with PILImage.open(path) as im:
        im.load()          # 完整解码：截断/0 字节文件在此抛错
        w, h = im.size
    return Path(path).read_bytes(), w, h


def _styles(font_name: str):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import ParagraphStyle
    base = dict(fontName=font_name, wordWrap="CJK")
    return {
        "title": ParagraphStyle("t", fontSize=20, leading=28,
                                alignment=TA_CENTER, spaceAfter=8, **base),
        "subtitle": ParagraphStyle("s", fontSize=10, leading=14,
                                   alignment=TA_CENTER,
                                   textColor=colors.HexColor("#606060"),
                                   spaceAfter=16, **base),
        "h1": ParagraphStyle("h1", fontSize=14, leading=20, spaceBefore=12,
                             spaceAfter=6,
                             textColor=colors.HexColor("#8B6914"), **base),
        "h2": ParagraphStyle("h2", fontSize=12, leading=17, spaceBefore=8,
                             spaceAfter=4, **base),
        "p": ParagraphStyle("p", fontSize=10.5, leading=16, spaceAfter=5,
                            **base),
        "quote": ParagraphStyle("q", fontSize=10.5, leading=16, spaceAfter=6,
                                leftIndent=14, borderWidth=0.5,
                                borderColor=colors.HexColor("#D4AF37"),
                                backColor=colors.HexColor("#FBF6E9"),
                                **base),
        "bullet": ParagraphStyle("b", fontSize=10, leading=15,
                                 leftIndent=12, spaceAfter=2, **base),
        "cap": ParagraphStyle("cap", fontSize=8.5, leading=12,
                              alignment=TA_CENTER,
                              textColor=colors.HexColor("#707070"),
                              spaceAfter=8, **base),
    }


def export(doc_ir: dict, out_path: Path) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (Image, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    font_name = register_pdf_font()  # 注册名（非系统字体名）
    st = _styles(font_name)
    story = []
    story.append(Paragraph(_esc(doc_ir["title"]), st["title"]))
    story.append(Paragraph(_esc(doc_ir.get("subtitle", "")), st["subtitle"]))

    for blk in doc_ir.get("blocks", []):
        kind = blk.get("type")
        try:
            if kind == "h1":
                story.append(Paragraph(_esc(blk["text"]), st["h1"]))
            elif kind == "h2":
                story.append(Paragraph(_esc(blk["text"]), st["h2"]))
            elif kind == "p":
                story.append(Paragraph(_esc(blk["text"]), st["p"]))
            elif kind == "quote":
                story.append(Paragraph(_esc(blk["text"]), st["quote"]))
            elif kind == "bullets":
                for item in blk.get("items", []):
                    story.append(Paragraph("• " + _esc(item), st["bullet"]))
            elif kind == "kv":
                for k, v in blk.get("items", []):
                    story.append(Paragraph(
                        f"<b>{_esc(k)}:</b> {_esc(v)}", st["p"]))
            elif kind == "table":
                _add_table(story, blk, ParagraphStyle,
                           colors, Table, TableStyle, font_name,
                           Paragraph, Spacer)
            elif kind == "image":
                path = blk.get("path")
                if path and Path(path).exists():
                    # 快照进内存：reportlab 的 Image 流在 build 阶段才读文件，
                    # 直接传路径的话坏图会在 build 时炸掉整份 PDF。
                    data, w, h = _image_snapshot(path)
                    width = min(IMG_WIDTH, w)
                    story.append(Image(BytesIO(data), width=width,
                                       height=width * h / w))
                    if blk.get("caption"):
                        story.append(Paragraph(_esc(blk["caption"]),
                                               st["cap"]))
            elif kind == "pagebreak":
                story.append(PageBreak())
        except Exception as e:  # noqa: BLE001 单块失败隔离
            print(f"[pdf] 跳过块 {kind}: {e}", file=sys.stderr)
            story.append(Paragraph("[本节内容渲染失败，已跳过]", st["p"]))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    # 内存缓冲后原子落盘：中途异常不留半截 .pdf
    buf = BytesIO()
    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            topMargin=42, bottomMargin=42,
                            leftMargin=48, rightMargin=48)
    doc.build(story, canvasmaker=lambda *a, **kw: rl_canvas.Canvas(buf, **kw))
    _atomic_write(out_path, buf.getvalue())
    return out_path


def _add_table(story, blk, ParagraphStyle, colors, Table, TableStyle,
               font_name: str, Paragraph, Spacer):
    # Paragraph/Spacer 必须显式传入：它们在 export() 里是局部导入的，
    # 模块级函数取不到（历史上因 NameError 让所有表格静默变成占位符）。
    header = [str(x) for x in (blk.get("header") or [])]
    rows = [[str(v) for v in r[:len(header)]] for r in
            (blk.get("rows") or [])]
    data = [header] + rows
    cell_style = ParagraphStyle("cell", fontName=font_name, fontSize=8.5,
                                leading=11.5, wordWrap="CJK")
    head_style = ParagraphStyle("head", fontName=font_name, fontSize=8.5,
                                leading=11.5, textColor=colors.white,
                                wordWrap="CJK")
    pdata = [[Paragraph(_esc(c), head_style) for c in header]] + \
            [[Paragraph(_esc(c), cell_style) for c in row] for row in rows]
    col_w = 460.0 / max(len(header), 1)
    t = Table(pdata, colWidths=[col_w] * len(header), repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#8B6914")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F7F3E8")]),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(t)
    if blk.get("note"):
        note_style = ParagraphStyle("note", fontName=font_name,
                                    fontSize=8, leading=11,
                                    textColor=colors.HexColor("#707070"))
        story.append(Paragraph("注: " + _esc(blk["note"]), note_style))
    story.append(Spacer(1, 6))
