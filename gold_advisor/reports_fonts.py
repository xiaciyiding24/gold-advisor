#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中文字体统一层（reports_fonts.py）

四种端（docx/pptx/pdf/matplotlib）各自的中文设置都在这里，
目标只有一个：任何环境下都不出乱码——找不到字体就显式报错，
绝不静默降级到缺字字体。

候选链: GOLD_ADVISOR_CN_FONT 环境变量 > 微软雅黑 > 其他系统中文字体

唯一例外: PDF 端在没有任何可用 TTF 时降级到 reportlab 内置 CID 字体
'STSong-Light'（无需任何字体文件即可渲染中文），保证 PDF 一定能产出；
matplotlib 端没有等价兜底——缺字体时显式抛 FontNotFound，
由调用方（safe_chart）隔离成"该图跳过"，绝不产出豆腐块图表。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional

CN_FONT_NAME = "微软雅黑"

#: 字体文件候选（按序探测）
_FONT_FILE_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",     # 微软雅黑
    r"C:\Windows\Fonts\msyh.ttf",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",   # 黑体
    r"C:\Windows\Fonts\simsun.ttc",   # 宋体
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]

#: matplotlib 字体名候选
_MPL_NAME_CANDIDATES = ["Microsoft YaHei", "SimHei", "PingFang SC",
                        "Noto Sans CJK SC", "WenQuanYi Micro Hei",
                        "Arial Unicode MS"]

#: PDF 兜底 CID 字体（reportlab 内置，无需字体文件）
_CID_FALLBACK_FONT = "STSong-Light"


class FontNotFound(RuntimeError):
    """系统中文字体缺失——显式报错并给出处置指引。"""


def _warn(msg: str) -> None:
    print(f"[font] {msg}", file=sys.stderr)


def _env_font_path() -> Optional[str]:
    """读取 GOLD_ADVISOR_CN_FONT；指向不存在的文件时显式报错（不静默忽略）。"""
    env = os.environ.get("GOLD_ADVISOR_CN_FONT")
    if not env:
        return None
    if not Path(env).exists():
        raise FontNotFound(
            f"环境变量 GOLD_ADVISOR_CN_FONT 指向的字体文件不存在: {env}\n"
            f"请修正该路径，或将其指向系统中文字体（如 "
            f"{_FONT_FILE_CANDIDATES[0]}）。\n"
            f"可用的候选字体文件: " + ", ".join(_FONT_FILE_CANDIDATES))
    return env


def find_cn_font_file() -> str:
    """定位一个可内嵌的中文字体文件（PDF 用）；找不到抛 FontNotFound。"""
    env = _env_font_path()
    if env:
        return env
    for p in _FONT_FILE_CANDIDATES:
        if Path(p).exists():
            return p
    raise FontNotFound(
        "未找到系统中文字体（候选: " + ", ".join(_FONT_FILE_CANDIDATES[:5])
        + "）。请安装微软雅黑/黑体，或设置环境变量 GOLD_ADVISOR_CN_FONT "
          "指向任意 .ttf/.ttc 中文字体文件。")


# ── Word（python-docx）──

def set_docx_run_font(run, size_pt: float = None, bold: bool = None,
                      color=None) -> None:
    """逐 run 设置中文字体（必须写 w:eastAsia，否则中文回落宋体/乱码）。"""
    from docx.oxml.ns import qn
    from docx.shared import Pt
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), CN_FONT_NAME)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def setup_docx_document(doc) -> None:
    """Normal 样式兜底设中文字体（防表格/未显式设置处漏设）。"""
    from docx.oxml.ns import qn
    from docx.shared import Pt
    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(12)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), CN_FONT_NAME)


# ── PPT（python-pptx）──

def set_pptx_run_font(run, size_pt: float = None, bold: bool = None,
                      color=None) -> None:
    """run 级同时写 a:latin + a:ea 双字体节点。color 支持 RGBColor/tuple。"""
    from pptx.dml.color import RGBColor
    from pptx.util import Pt as PPt
    f = run.font
    if size_pt is not None:
        f.size = PPt(size_pt)
    if bold is not None:
        f.bold = bold
    if color is not None:
        f.color.rgb = (color if isinstance(color, RGBColor)
                       else RGBColor(*color))
    # a:latin / a:ea
    rPr = run._r.get_or_add_rPr()
    ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    for tag in ("a:latin", "a:ea"):
        el = rPr.find(f"{{{ns}}}{tag.split(':')[1]}")
        if el is None:
            from lxml import etree
            el = etree.SubElement(rPr, f"{{{ns}}}{tag.split(':')[1]}")
        el.set("typeface", CN_FONT_NAME)


# ── PDF（reportlab）──

def _register_cid_fallback(reason: str) -> str:
    """降级到 reportlab 内置 CID 中文字体（无需任何字体文件即可渲染中文）。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    try:
        pdfmetrics.getFont(_CID_FALLBACK_FONT)
    except KeyError:
        pdfmetrics.registerFont(UnicodeCIDFont(_CID_FALLBACK_FONT))
    _warn(f"PDF 中文字体降级为内置 CID 字体 {_CID_FALLBACK_FONT}（原因: {reason}）")
    return _CID_FALLBACK_FONT


def register_pdf_font() -> str:
    """注册中文字体并返回字体名。

    优先内嵌系统 TTF（'GoldCJK'）；找不到/注册失败时降级到 reportlab
    内置 CID 字体 'STSong-Light'，保证 PDF 一定能产出（不因缺字体整份失败）。
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    name = "GoldCJK"
    try:
        pdfmetrics.getFont(name)
        return name  # 已注册
    except KeyError:
        pass
    try:
        path = find_cn_font_file()
    except FontNotFound as e:
        return _register_cid_fallback(str(e).splitlines()[0])
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
    except Exception as e:  # noqa: BLE001
        return _register_cid_fallback(f"字体注册失败: {path} → {e}")
    return name


# ── matplotlib ──

def _mpl_available_families(names: List[str]) -> List[str]:
    """逐个校验候选字体是否真的装了（matplotlib 未命中会静默回退 DejaVu）。"""
    from matplotlib import font_manager
    ok: List[str] = []
    for n in names:
        try:
            font_manager.findfont(n, fallback_to_default=False)
        except ValueError:
            continue
        except Exception:  # noqa: BLE001 字体缓存异常等，按"未命中"处理
            continue
        ok.append(n)
    return ok


def register_matplotlib() -> None:
    """Agg 后端注入中文字体链 + 修负号；找不到中文字体显式报错。

    与 PDF 路径一致：绝不静默回退到 DejaVu Sans（那会让中文变成 □□□）。
    抛 FontNotFound，由调用方（charts.safe_chart）隔离为"该图跳过"。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = list(_MPL_NAME_CANDIDATES)
    env = _env_font_path()  # 指向不存在 → 显式报错
    if env:
        try:
            from matplotlib import font_manager
            font_manager.fontManager.addfont(env)
            real_name = font_manager.FontProperties(fname=env).get_name()
            if real_name and real_name not in names:
                names.insert(0, real_name)
        except Exception as e:  # noqa: BLE001
            # 字体文件存在但 matplotlib 解析不了（如部分 .ttc）：不致命，
            # 继续用系统候选链，只是该文件不参与图表渲染。
            _warn(f"GOLD_ADVISOR_CN_FONT={env} 无法被 matplotlib 解析（{e}），"
                  f"改用系统候选字体")

    matched = _mpl_available_families(names)
    if not matched:
        raise FontNotFound(
            "未找到任何可用的中文字体，matplotlib 会静默回退到 DejaVu Sans "
            "导致中文渲染为方块（□□□）。已校验候选: " + ", ".join(names) +
            "。请安装微软雅黑/黑体，或设置环境变量 GOLD_ADVISOR_CN_FONT "
            "指向任意 .ttf/.ttc 中文字体文件。")
    plt.rcParams["font.sans-serif"] = matched
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["axes.unicode_minus"] = False  # 负号乱码历史坑
