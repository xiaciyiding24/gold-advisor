#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PPT 导出器（reports_ppt.py）—— python-pptx，16:9

防溢出标准（历史交付沉淀）：表格 >12 行截断；run 级 a:latin + a:ea
双字体节点；**每页 bullets 按版心高度动态分页**（原固定 28 条上限与
13.5pt 正文的版心高度不自洽，28 条需 ~546pt 超出 414pt 版心）。
逐块异常隔离：单张坏图只丢该图；产物先写 .tmp 再 os.replace 原子落盘。
"""
from __future__ import annotations

import math
import os
import sys
import unicodedata
from pathlib import Path

from gold_advisor.reports_fonts import set_pptx_run_font

SLIDE_W = 13.333
SLIDE_H = 7.5
MAX_BULLETS = 28          # 单页条数硬上限（实际由版心高度动态决定）
MAX_TABLE_ROWS = 12
BODY_SIZE = 13.5
TITLE_SIZE = 26
SECTION_SIZE = 30

#: 版心几何（与 _content_tf 一致）
CONTENT_TOP = 1.35        # 正文框顶（in）
CONTENT_BOTTOM = 0.4      # 正文框底留白（in）
LINE_SPACING = 1.32       # 行高系数（估高用：雅黑等中文字体行高约 1.3×）
PARA_SPACE_AFTER = 6      # 段后距（pt）
HEIGHT_MARGIN = 0.97      # 版心安全系数（估高偏差兜底）

#: 块级失败占位文案
PLACEHOLDER_TEXT = "[本节内容渲染失败，已跳过]"
IMAGE_PLACEHOLDER_TEXT = "[图片渲染失败，已跳过]"

GOLD = (139, 105, 20)
GRAY = (96, 96, 96)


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


def _blank(prs):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    layout = prs.slide_layouts[6]  # blank
    return prs.slides.add_slide(layout)


def _text_slide(prs, title=None):
    slide = _blank(prs)
    box = None
    if title:
        box = slide.shapes.add_textbox(_in(0.55), _in(0.32),
                                       _in(SLIDE_W - 1.1), _in(1.0))
        tf = box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        set_pptx_run_font(p.add_run(), size_pt=TITLE_SIZE, bold=True,
                          color=GOLD)
        p.runs[0].text = title
    return slide, box


def _in(v):
    from pptx.util import Inches
    return Inches(v)


def _content_tf(slide, top=CONTENT_TOP):
    box = slide.shapes.add_textbox(_in(0.6), _in(top),
                                   _in(SLIDE_W - 1.2),
                                   _in(SLIDE_H - top - CONTENT_BOTTOM))
    tf = box.text_frame
    tf.word_wrap = True
    return tf


def _para(tf, text, size=BODY_SIZE, bold=False, color=None, first=False,
          bullet=True):
    p = tf.paragraphs[0] if first and not tf.paragraphs[0].runs \
        else tf.add_paragraph()
    r = p.add_run()
    r.text = ("• " if bullet and text else "") + text
    set_pptx_run_font(r, size_pt=size, bold=bold, color=color)
    p.space_after = _pt(PARA_SPACE_AFTER)
    return p


def _pt(v):
    from pptx.util import Pt
    return Pt(v)


# ── 版心高度估算（防溢出）──

def _content_height_pt() -> float:
    """正文框可用高度（pt）。"""
    return (SLIDE_H - CONTENT_TOP - CONTENT_BOTTOM) * 72.0


def _text_units(text: str) -> float:
    """字宽估算（单位 em）：全角=1.0，半角=0.55。"""
    total = 0.0
    for ch in text:
        total += 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") \
            else 0.55
    return total


def _est_lines(text: str, size: float) -> int:
    """按正文框宽度估算换行后的行数。"""
    usable_pt = (SLIDE_W - 1.2) * 72.0
    per_line = max(1.0, usable_pt / max(size, 1.0))
    units = _text_units(text) + 2.0        # "• " 前缀
    return max(1, int(math.ceil(units / per_line)))


def _para_height_pt(text: str, size: float) -> float:
    """单条要点占高（pt，含段后距）。"""
    return _est_lines(text, size) * size * LINE_SPACING + PARA_SPACE_AFTER


def _split_bullets(items, avail_pt=None):
    """按版心高度把要点切分成多页（每页不溢出，超出的顺延到下一页）。"""
    avail = avail_pt if avail_pt is not None else \
        _content_height_pt() * HEIGHT_MARGIN
    chunks, cur, used = [], [], 0.0
    for it in items:
        text = str(it[0])
        size = float(it[1] or BODY_SIZE)
        h = _para_height_pt(text, size)
        if cur and (used + h > avail or len(cur) >= MAX_BULLETS):
            chunks.append(cur)
            cur, used = [], 0.0
        cur.append(it)
        used += h
    if cur:
        chunks.append(cur)
    return chunks


def _add_table(slide, blk):
    header = [str(x) for x in (blk.get("header") or [])]
    rows = [[str(v) for v in r[:len(header)]]
            for r in (blk.get("rows") or [])[:MAX_TABLE_ROWS]]
    truncated = len(blk.get("rows") or []) > MAX_TABLE_ROWS
    if not header or not rows:
        return
    n_rows = len(rows) + 1
    n_cols = len(header)
    left, top = _in(0.55), _in(1.5)
    width = _in(SLIDE_W - 1.1)
    height = _in(min(0.42 * n_rows, SLIDE_H - 2.4))
    gfx = slide.shapes.add_table(n_rows, n_cols, left, top, width, height)
    table = gfx.table
    for j, h in enumerate(header):
        cell = table.cell(0, j)
        cell.text = ""
        r = cell.text_frame.paragraphs[0].add_run()
        r.text = h
        set_pptx_run_font(r, size_pt=11, bold=True, color=(255, 255, 255))
        _fill_cell(cell, (139, 105, 20))
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            cell = table.cell(i, j)
            cell.text = ""
            r = cell.text_frame.paragraphs[0].add_run()
            r.text = val
            set_pptx_run_font(r, size_pt=10.5)
            if i % 2 == 0:
                _fill_cell(cell, (247, 243, 232))
    if truncated or blk.get("note"):
        note = (blk.get("note") or "")
        if truncated:
            note = "（表格已截断至 %d 行）%s" % (MAX_TABLE_ROWS, note)
        box = slide.shapes.add_textbox(_in(0.55), _in(SLIDE_H - 0.85),
                                       _in(SLIDE_W - 1.1), _in(0.55))
        tf = box.text_frame
        tf.word_wrap = True
        _para(tf, "注: " + note, size=9, color=GRAY, first=True,
              bullet=False)


def _fill_cell(cell, rgb):
    from pptx.dml.color import RGBColor
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(*rgb)


def _image_size(path):
    """完整解码图片取尺寸；损坏/截断文件抛异常（由块级 except 兜住）。"""
    from PIL import Image as PILImage
    with PILImage.open(path) as im:
        im.load()
        return im.size


def export(doc_ir: dict, out_path: Path) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)

    # 封面
    slide = _blank(prs)
    tf = _content_tf(slide, top=2.2)
    _para(tf, doc_ir["title"], size=34, bold=True, color=GOLD, first=True,
          bullet=False)
    _para(tf, doc_ir.get("subtitle", ""), size=14, color=GRAY, bullet=False)

    pending_bullets = []  # (text, size, color)

    def flush_bullets(title_ctx=None):
        """把积压要点按版心高度切成多页幻灯片（不静默丢内容）。"""
        nonlocal pending_bullets
        if not pending_bullets:
            return
        chunks = _split_bullets(pending_bullets)
        for i, chunk in enumerate(chunks):
            title = title_ctx or "要点"
            if i > 0:
                title = f"{title}（续{i + 1}）"
            slide, _ = _text_slide(prs, title)
            tf2 = _content_tf(slide)
            first = True
            for text, size, color in chunk:
                _para(tf2, text, size=size, color=color, first=first)
                first = False
        pending_bullets = []

    for blk in doc_ir.get("blocks", []):
        kind = blk.get("type")
        try:
            if kind == "h1":
                flush_bullets()
                s, _ = _text_slide(prs, blk["text"])
                # 占位：后续内容可能跟在此页
                pending_bullets = []
            elif kind == "h2":
                pending_bullets.append((blk["text"], 15, GOLD))
            elif kind == "p":
                pending_bullets.append((blk["text"], BODY_SIZE, None))
            elif kind == "quote":
                pending_bullets.append(("【结论】" + blk["text"], 13, GOLD))
            elif kind == "bullets":
                for item in blk.get("items", []):
                    pending_bullets.append((str(item), 12.5, None))
            elif kind == "kv":
                for k, v in blk.get("items", []):
                    pending_bullets.append((f"{k}: {v}", 12.5, None))
            elif kind == "table":
                flush_bullets()
                s, _ = _text_slide(prs, blk.get("title", ""))
                _add_table(s, blk)
            elif kind == "image":
                flush_bullets()
                path = blk.get("path")
                if path and Path(path).exists():
                    # 先完整解码取尺寸：坏图在这里就被发现，
                    # 不至于在 add_picture 时炸掉整份导出。
                    w, h = _image_size(path)
                    s, _ = _text_slide(prs, blk.get("caption", ""))
                    max_w, max_h = SLIDE_W - 1.2, SLIDE_H - 2.1
                    scale = min(max_w / w, max_h / h)
                    s.shapes.add_picture(path, _in((SLIDE_W - w * scale) / 2),
                                         _in(1.45 + (max_h - h * scale) / 2),
                                         _in(w * scale), _in(h * scale))
            elif kind == "pagebreak":
                flush_bullets()
        except Exception as e:  # noqa: BLE001 单块失败隔离
            print(f"[ppt] 跳过块 {kind}: {e}", file=sys.stderr)
            flush_bullets()
            ph = IMAGE_PLACEHOLDER_TEXT if kind == "image" \
                else PLACEHOLDER_TEXT
            pending_bullets.append((ph, 12.5, GRAY))
    flush_bullets()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_save(out_path, prs.save)
    return out_path
