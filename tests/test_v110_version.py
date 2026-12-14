#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本历史完整性测试：升版后旧版本条目不得丢失（v1.0.0/v1.1.0 changelog 保序）。

v1.1.0 引入的版本一致性钉在升版到 1.2.0 后迁移到 test_v120_version.py；
本文件保留为"历史 changelog 完整性"守卫，确保每次升版不覆盖既有条目。
"""
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_changelog_history_preserved():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    log = text.split("## 版本更新日志")[1]
    assert "### v1.1.0" in log, "v1.1.0 条目丢失"
    assert "### v1.0.0" in log, "v1.0.0 条目丢失"


def test_changelog_order_desc():
    """最新版本条目应排在最前（v1.2.0 在 v1.1.0 之前）。"""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    log = text.split("## 版本更新日志")[1]
    assert log.index("### v1.2.0") < log.index("### v1.1.0") < log.index("### v1.0.0")
