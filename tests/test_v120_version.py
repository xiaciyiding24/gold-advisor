#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本一致性钉测试（漂移无关）。

不写死具体版本号——只断言"所有该同步的地方都等于包里的 VERSION"。
这样升版本时不会忘记某一处（历史坑），也不会因为升版本而全线飘红。
具体版本值由 tests/test_v130_version.py 钉。
"""
import json
from pathlib import Path

from gold_advisor import VERSION

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_version_not_empty():
    assert VERSION and isinstance(VERSION, str)
    assert len(VERSION.split(".")) == 3


def test_skill_md_version_synced():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert f"v{VERSION}" in text or VERSION in text


def test_readme_version_synced():
    text = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
    assert f"v{VERSION}" in text or VERSION in text


def test_plugin_json_version_synced():
    p = SKILL_DIR / ".codebuddy-plugin" / "plugin.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["version"] == VERSION


def test_config_yaml_header_synced():
    text = (SKILL_DIR / "config.yaml").read_text(encoding="utf-8")
    assert VERSION in text.splitlines()[0], "config.yaml 首行应标注当前版本"


def test_requirements_header_synced():
    text = (SKILL_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert VERSION in text.splitlines()[0], "requirements.txt 首行应标注当前版本"


def test_agent_frontmatter_version_synced():
    text = (SKILL_DIR / "agents" / "gold-advisor.md").read_text(
        encoding="utf-8")
    head = text.split("---")[1] if text.startswith("---") else ""
    assert f"version: {VERSION}" in head, "agents frontmatter 缺 version"


def test_skill_md_has_mcp_section():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "## MCP 服务" in text
    assert "mcp_server.py" in text


def test_mcp_server_file_exists():
    assert (SKILL_DIR / "scripts" / "mcp_server.py").exists()


def test_daily_ops_reference_exists():
    p = SKILL_DIR / "references" / "daily-ops.md"
    assert p.exists()
    text = p.read_text(encoding="utf-8")
    assert "校准" in text and "诚实" in text
