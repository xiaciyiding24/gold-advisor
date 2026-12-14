#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""投研经理判断层（judgment_judgment.py）

量化引擎输出 → build_review_brief（结构化审阅材料）→
ZCode 按 references/analyst-judgment.md 框架扮演投研经理研判 →
finalize（校验并合并投研经理观点：方向修正/理由/风险/少数派异议）。
判断层是"人味"所在：量化给概率，经理给观点，两者都留痕。
"""
from __future__ import annotations

from typing import Optional

VALID_DIRECTIONS = {"up", "down", "neutral"}


def build_review_brief(fc: dict, factor_result: Optional[dict] = None,
                       extra_context: str = "") -> str:
    """生成供投研经理审阅的结构化材料（Markdown）。"""
    lines = [f"# 投研审阅材料：{fc.get('name', fc.get('iid'))}",
             f"- 标的: {fc.get('iid')} ｜ 现价: {fc.get('spot')} "
             f"{fc.get('currency', '')} ｜ 数据日: {fc.get('as_of')}",
             f"- 量化因子总分: {fc.get('factor_total')} "
             f"（{fc.get('factor_signal')}，"
             f"{fc.get('factors_ok')}/8 因子有效）",
             f"- 模型可用: {fc.get('models_ok')}/4 ｜ "
             f"波动率方法: {fc.get('model_meta', {}).get('vol_method')} "
             f"｜ 置信度: {fc.get('confidence')}",
             "",
             "## 各周期量化集成观点",
             "| 周期 | 预期收益 | P10~P90 | 上涨概率 | 方向 |",
             "|---|---|---|---|---|"]
    for h, hd in fc.get("horizons", {}).items():
        lines.append(
            f"| {hd.get('zh', h)} | {hd.get('expected_ret_pct')}% "
            f"| {hd.get('p10_pct')}% ~ {hd.get('p90_pct')}% "
            f"| {hd.get('prob_up')} | {hd.get('direction')} |")
    lines.append("")
    lines.append("## 分模型预估（%）")
    for h, hd in fc.get("horizons", {}).items():
        ests = hd.get("model_ests") or {}
        if ests:
            txt = "，".join(f"{k} {v}" for k, v in ests.items())
            lines.append(f"- {hd.get('zh', h)}: {txt}")

    fr = factor_result or {}
    factors = fr.get("factors") or []
    if factors:
        lines += ["", "## 八因子明细（正=利多黄金）"]
        for f in factors:
            flag = "✓" if f.get("data_ok") else "✗ 数据缺失"
            lines.append(f"- **{f.get('name')}** {f.get('score'):+} "
                         f"[{flag}] {f.get('note', '')}")

    inv = fc.get("invalidation") or {}
    if inv:
        lines += ["", f"## 失效条件：{inv.get('level')} {inv.get('note', '')}"]
    if extra_context:
        lines += ["", "## 补充定性输入（新闻/舆情/事件）", extra_context]
    lines += ["", "## 研判要求（见 references/analyst-judgment.md）",
              "1. 检查因子间矛盾（如实际利率利空 vs 地缘利多）并按层级裁决",
              "2. 结合事件日历（FOMC/CPI/地缘）修正短周期方向",
              "3. 长周期核对央行购金与实际利率趋势是否支持量化结论",
              "4. 给出 final_direction（可否决量化方向）、rationale、"
              "key_risks、dissent（少数派观点）"]
    return "\n".join(lines)


def finalize(fc: dict, pm_view: dict) -> dict:
    """校验并合并投研经理观点到预测结果。

    pm_view 结构:
      {
        "rationale": str（必填，研判理由）,
        "final_direction": {"1w": "up", ...}（可选，按周期否决量化方向）,
        "prob_adjust": {"1m": +0.05}（可选，概率修正幅度）,
        "key_risks": [...], "dissent": str,
        "extra": {...}（事件输入回填）
      }
    """
    if not isinstance(pm_view, dict) or not str(pm_view.get("rationale", "")).strip():
        raise ValueError("投研经理观点缺少 rationale（研判理由必填）")
    out = dict(fc)
    final_dirs = pm_view.get("final_direction") or {}
    prob_adj = pm_view.get("prob_adjust") or {}
    horizons = dict(out.get("horizons", {}))
    for h, hd in horizons.items():
        hd = dict(hd)
        pm_dir = None
        if h in final_dirs:
            d = str(final_dirs[h]).lower()
            if d not in VALID_DIRECTIONS:
                raise ValueError(f"非法方向: {h}={d}（应为 up/down/neutral）")
            hd["pm_direction"] = d
            hd["quant_direction"] = hd.get("direction")
            hd["direction"] = d
            pm_dir = d
        if h in prob_adj:
            try:
                adj = float(prob_adj[h])
            except (TypeError, ValueError):
                continue
            hd["prob_up"] = round(min(0.99, max(0.01,
                                                hd.get("prob_up", 0.5) + adj)), 3)
            hd["pm_prob_adjust"] = adj
            p = hd["prob_up"]
            derived = ("up" if p >= 0.55 else
                       "down" if p <= 0.45 else "neutral")
            if pm_dir is not None and derived != pm_dir:
                # 经理显式给的 final_direction 是"方向否决"（最高优先级），
                # 不得被 prob_adjust 静默覆盖；冲突留痕供人工复核。
                hd["direction_conflict"] = {"pm_direction": pm_dir,
                                            "derived_from_prob": derived}
            else:
                hd["direction"] = derived
        horizons[h] = hd
    out["horizons"] = horizons
    main = horizons.get("1y") or next(iter(horizons.values()), {})
    if main:
        out["direction"] = main.get("direction", out.get("direction"))
    review = {
        "reviewer": "投研经理",
        "rationale": str(pm_view["rationale"]).strip(),
        "key_risks": [str(x) for x in (pm_view.get("key_risks") or [])],
        "dissent": str(pm_view.get("dissent", "")).strip(),
        "overrides": {"directions": {k: str(v) for k, v in final_dirs.items()},
                      "prob_adjust": {k: float(v) for k, v in
                                      prob_adj.items()
                                      if str(k).replace(".", "").isdigit()
                                      or isinstance(v, (int, float))}},
    }
    if pm_view.get("extra"):
        review["extra"] = pm_view["extra"]
    out["pm_review"] = review
    out["judged"] = True
    return out
