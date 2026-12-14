#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""标准分析管线（pipeline.py）

数据 → 因子 → 预测 → （投研经理判断）→ 存证 → 输出。
CLI 与 SKILL.md 工作流共用的唯一分析入口。
"""
from __future__ import annotations

from typing import List, Optional

from . import config
from gold_advisor.judgment_judgment import finalize
from gold_advisor import kb_forecast_store as forecast_store
from gold_advisor.models_ensemble import run_forecast


def analyze_instrument(iid: str, horizons: Optional[List[str]] = None,
                       mc_paths: Optional[int] = None,
                       save: Optional[bool] = None,
                       judgment_text: str = "",
                       pm_view: Optional[dict] = None,
                       ctx: Optional[dict] = None) -> dict:
    """单标的完整分析。

    Args:
        iid: 标的 ID
        save: 是否写入预测存证（默认取 config knowledge_base.enabled）
        judgment_text: 投研经理结论摘要（存证用）
        pm_view: 判断层结构化观点（finalize 校验合并）
    """
    fc = run_forecast(iid, horizons=horizons, mc_paths=mc_paths, ctx=ctx)
    if not fc.get("ok"):
        return fc
    if pm_view is not None:
        fc = finalize(fc, pm_view)
    if save is None:
        save = bool(config.load_config().get("knowledge_base", {})
                    .get("enabled", True))
    if save:
        try:
            fc["store_id"] = forecast_store.save_forecast(
                fc, judgment=judgment_text or
                (fc.get("pm_review", {}) or {}).get("rationale", ""))
        except Exception as e:  # noqa: BLE001 存证失败不阻断分析
            fc["store_error"] = str(e)
    return fc


def analyze_batch(iids: List[str], **kwargs) -> dict:
    """批量分析（逐标的容错）。

    支持 `pm_views={iid: pm_view}` 批量注入投研经理观点（按标的分发），
    与单标的 `pm_view=` 互斥——两者同时给出时以 pm_views 为准。
    """
    pm_views = kwargs.pop("pm_views", None)
    out = {}
    for iid in iids:
        try:
            kw = dict(kwargs)
            if pm_views:
                pv = pm_views.get(iid)
                if pv is not None:
                    kw["pm_view"] = pv
            out[iid] = analyze_instrument(iid, **kw)
        except Exception as e:  # noqa: BLE001
            out[iid] = {"iid": iid, "ok": False, "error": str(e)}
    return out
