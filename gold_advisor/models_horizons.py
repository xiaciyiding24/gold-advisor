#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预测周期定义（models_horizons.py）"""
from __future__ import annotations

#: 预测周期 → 自然日（展示口径）
HORIZON_DAYS = {"1w": 7, "1m": 30, "3m": 91, "6m": 182, "1y": 365}
#: 预测周期 → 交易日（建模口径）
HORIZON_TD = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": 252}
#: 周期顺序
ORDER = ["1w", "1m", "3m", "6m", "1y"]
#: 周期中文名
ZH = {"1w": "未来1周", "1m": "未来1个月", "3m": "未来3个月",
      "6m": "未来半年", "1y": "未来1年"}


def is_valid(h: str) -> bool:
    return h in HORIZON_DAYS
