#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gold-advisor 黄金投资分析 skill（v1.4.0）

多标的（金价类 + ETF + 黄金股类）× 多周期（回溯最长 200 年 +
预测 1 周/1 月/3 月/半年/1 年）× 多因子量化 + 投研经理判断层 +
Word/PDF/PPT 报告 + 知识库双向同步 + 预测命中率跟踪 + MCP Server。
"""
import sys as _sys

# 不写 .pyc：本 skill 包会被上传/分发，__pycache__ 里的 .pyc 会被上传系统
# 判为"不支持的文件类型"直接拒收整个包。入口脚本已各自设置，这里再兜一层，
# 防止第三方以 `import gold_advisor` 方式引入时又生成一批 .pyc。
_sys.dont_write_bytecode = True

VERSION = "1.4.0"
SKILL_NAME = "gold-advisor"
