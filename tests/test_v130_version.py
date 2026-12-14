#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.3.0 版本与新能力钉测试。"""
import json
from pathlib import Path

from gold_advisor import VERSION

SKILL_DIR = Path(__file__).resolve().parents[1]


def test_version_is_140():
    assert VERSION == "1.4.0"


# ── 新增文件存在 ────────────────────────────────────────────

def test_new_files_exist():
    for rel in ("scripts/preflight.py",
                "references/data-quality.md",
                "references/cli-reference.md",
                "gold_advisor/data_sina_client.py",
                "gold_advisor/hitrule.py"):
        assert (SKILL_DIR / rel).exists(), f"缺少 {rel}"


# ── SKILL.md 结构（Step N / 默认值表 / 输出模板 / 探测） ────

def test_skill_md_has_step_structure():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "## Step 0" in text, "缺少 Step 0 环境探测"
    assert "## Step 1" in text
    assert "输出模板" in text, "缺少输出模板"
    assert "参数默认值" in text, "缺少参数默认值表"
    assert "preflight.py" in text, "未引用 preflight 探测脚本"


def test_skill_md_has_triggers():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for trig in ("金价会涨吗", "黄金能买吗", "现在能买黄金吗",
                 "黄金投资", "gold forecast"):
        assert trig in text, f"SKILL.md 缺少触发词: {trig}"


def test_skill_md_documents_data_quality():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for k in ("data_quality", "live", "local", "stale", "mock"):
        assert k in text, f"SKILL.md 未说明数据质量等级 {k}"


# ── agents frontmatter 有中文触发词 ─────────────────────────

def test_agent_has_chinese_triggers():
    text = (SKILL_DIR / "agents" / "gold-advisor.md").read_text(
        encoding="utf-8")
    head = text.split("---")[1] if text.startswith("---") else ""
    assert "金价" in head, "agents frontmatter 缺中文触发词"


# ── plugin.json ────────────────────────────────────────────

def test_plugin_json_has_version_and_avatar_field():
    """avatar 字段是构建脚本的必填项——头像由 build_expert_package.py 在
    打包时程序化生成（仓库内不留二进制），所以源包里没有 avatars/ 目录
    是正常的，但字段本身绝不能删（否则打包自检直接 KeyError）。"""
    p = SKILL_DIR / ".codebuddy-plugin" / "plugin.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["version"] == VERSION
    assert data.get("avatar") == "avatars/expert.png"
    src = (SKILL_DIR / "build_expert_package.py").read_text(encoding="utf-8")
    assert "avatars/expert.png" in src, "构建脚本应生成头像"
    assert "generate_avatar" in src


# ── requirements 含 mcp ────────────────────────────────────

def test_requirements_includes_mcp():
    text = (SKILL_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert "mcp" in text.lower(), "requirements.txt 缺 mcp（MCP Server 运行依赖）"


# ── config.yaml 无死键 / 保留新键 ───────────────────────────

def test_config_has_no_dead_keys():
    """这 5 个键历史上从未被代码读取，只存在于 config 与 _DEFAULTS。"""
    text = (SKILL_DIR / "config.yaml").read_text(encoding="utf-8")
    for dead in ("backend:", "horizons:", "ci_levels:", "auto_sync:",
                 "include_charts:"):
        assert dead not in text, f"config.yaml 仍有死键 {dead}"


def test_config_keeps_use_local_store():
    from gold_advisor import config
    assert "use_local_store" in config.load_config()["data_source"]
