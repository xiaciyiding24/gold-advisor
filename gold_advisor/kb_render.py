#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库载荷渲染（kb_render.py）：分析结果 → Markdown/机器可读文本。"""
from __future__ import annotations

import ast
import json
from typing import Optional

DIRECTION_ZH = {"up": "看多", "down": "看空", "neutral": "中性"}

# 机器行用 repr() 输出，NaN/Infinity 会写成裸名字 nan/inf——
# literal_eval 不认裸名字，先把它们换成 float 常量再解析。
_FLOAT_NAMES = {"nan": float("nan"), "inf": float("inf")}


class _FloatNameTransformer(ast.NodeTransformer):
    """把 nan/inf 名字节点换成 float 常量；其余名字保持原样
    （literal_eval 会直接报错 → 视为非法载荷）。"""

    def visit_Name(self, node):
        if node.id in _FLOAT_NAMES:
            return ast.copy_location(
                ast.Constant(value=_FLOAT_NAMES[node.id]), node)
        return node


def _safe_literal(text: str):
    """安全解析字面量（禁 eval：内容来自用户知识库目录的任意 .md）。

    只接受字面量结构（dict/list/tuple/数字/字符串/布尔）+ nan/inf；
    任何表达式、函数调用、属性访问都被 ast.literal_eval 拒绝。
    """
    tree = ast.parse(text.strip(), mode="eval")
    tree = _FloatNameTransformer().visit(tree)
    ast.fix_missing_locations(tree)
    return ast.literal_eval(tree)


def machine_line(fc: dict) -> str:
    """机器可读行（dict repr 而非 CSV——键值复杂度使 CSV 不可靠，历史坑）。"""
    horizons = {}
    for h, hd in (fc.get("horizons") or {}).items():
        horizons[h] = {"direction": hd.get("direction"),
                       "prob_up": hd.get("prob_up"),
                       "expected_ret_pct": hd.get("expected_ret_pct"),
                       "p10_pct": hd.get("p10_pct"),
                       "p90_pct": hd.get("p90_pct")}
    payload = {"v": 1, "iid": fc.get("iid"), "as_of": fc.get("as_of"),
               "spot": fc.get("spot"), "currency": fc.get("currency"),
               "factor_total": fc.get("factor_total"),
               "signal": fc.get("factor_signal"),
               "confidence": fc.get("confidence"),
               "judged": bool(fc.get("judged")),
               "horizons": horizons}
    return f"<!-- gold-forecast: {payload!r} -->"


def parse_machine_line(text: str) -> Optional[dict]:
    """从 markdown 文本解析机器可读行（读回用）。

    安全：只接受 dict 字面量（ast.literal_eval），不执行任何表达式——
    知识库 md 来自用户目录（Obsidian vault 等），任何能往该目录写文件的
    一方（云盘同步笔记、被入侵的 vault）都能植入一行载荷，故绝不 eval。
    解析失败返回 None，不抛异常打断读回流程。
    """
    marker = "<!-- gold-forecast: "
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(marker) and s.endswith("-->"):
            try:
                data = _safe_literal(s[len(marker):-3])
            except Exception:  # noqa: BLE001 非法/恶意载荷 → 忽略该行
                return None
            return data if isinstance(data, dict) else None
    return None


def summary_markdown(fc: dict) -> str:
    """单标的预测摘要 Markdown（知识库主载荷）。"""
    from gold_advisor.models_horizons import ORDER, ZH
    lines = [f"# 黄金分析：{fc.get('name')}（{fc.get('iid')}）",
             "",
             f"- 现价: {fc.get('spot')} {fc.get('currency', '')}"
             f"（数据日 {fc.get('as_of')}）",
             f"- 八因子: {fc.get('factor_total', 0):+}"
             f"（{fc.get('factor_signal')}，{fc.get('factors_ok', 0)}/8 有效）",
             f"- 模型: {fc.get('models_ok', 0)}/4 可用 ｜ "
             f"置信度 {fc.get('confidence')}",
             "",
             "| 周期 | 方向 | 预期 | P10~P90 | 胜率 |",
             "|---|---|---|---|---|"]
    for h in ORDER:
        hd = (fc.get("horizons") or {}).get(h)
        if not hd:
            continue
        lines.append(
            f"| {hd.get('zh', ZH.get(h, h))} "
            f"| {DIRECTION_ZH.get(hd.get('direction'), '—')} "
            f"| {hd.get('expected_ret_pct', 0):+.2f}% "
            f"| [{hd.get('p10_pct', 0):+.2f}% ~ {hd.get('p90_pct', 0):+.2f}%] "
            f"| {hd.get('prob_up', 0):.0%} |")
    inv = fc.get("invalidation") or {}
    if inv.get("level"):
        lines += ["", f"- 失效位: {inv['level']}（{inv.get('note', '')}）"]
    pm = fc.get("pm_review")
    if pm:
        lines += ["", "## 投研经理研判", pm.get("rationale", "")]
        for r in pm.get("key_risks") or []:
            lines.append(f"- 风险: {r}")
        if pm.get("dissent"):
            lines.append(f"- 少数派异议: {pm['dissent']}")
    if fc.get("proxy_note"):
        lines += ["", f"> 口径: {fc['proxy_note']}"]
    lines += ["", "## 因子明细"]
    for f in fc.get("factor_detail") or []:
        mark = "✓" if f.get("data_ok") else "✗"
        lines.append(f"- [{mark}] {f.get('name')} {f.get('score', 0):+} "
                     f"{f.get('note', '')}")
    lines += ["", machine_line(fc), "",
              "> gold-advisor 量化参考，非投资建议；预测为概率分布。",
              ""]
    return "\n".join(lines)


def factors_text(fc: dict) -> str:
    """因子表纯文本（紧凑载荷）。"""
    out = {"iid": fc.get("iid"), "as_of": fc.get("as_of"),
           "total": fc.get("factor_total"),
           "signal": fc.get("factor_signal"), "factors": []}
    for f in fc.get("factor_detail") or []:
        out["factors"].append({"name": f.get("name"),
                               "score": f.get("score"),
                               "ok": bool(f.get("data_ok")),
                               "note": f.get("note", "")})
    return json.dumps(out, ensure_ascii=False, indent=1)
