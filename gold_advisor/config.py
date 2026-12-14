#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置加载与路径解析（config.py）

优先级（高→低）：
  环境变量 GOLD_ADVISOR_* > config.yaml > 内置默认
二进制产物（xlsx/docx/pptx）一律输出到用户目录 ~/.gold-advisor/outputs/，
不放 skill 包内（防上传系统拒收二进制）。
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG_PATH = SKILL_DIR / "config.yaml"

# 内置默认（与 config.yaml 保持一致的键结构）
# 注意：只放**代码真正会读**的键。历史上这里放过 backend / forecast.horizons /
# forecast.ci_levels / knowledge_base.auto_sync / output.include_charts 五个
# 死键——代码从不读取，但用户看到就以为可调（"置信区间分位 P10-P90" 尤其误导）。
# 真实来源分别是：instruments.py 的 backends/quote_backends、
# models_horizons.py 的 ORDER、models_monte_carlo.py 的固定分位、
# build_report(include_charts=) 入参、kb_cli.py write 手动触发。
_DEFAULTS: dict = {
    "data_source": {
        "retry": 3,
        "timeout": 10,
        "cache_ttl": 600,
        "history_days_default": 250,
        # 网络全挂时用本地 SQLite 价格库兜底（daily 例行累积的真实历史）
        "use_local_store": True,
    },
    "forecast": {
        "mc_paths": 2000,
    },
    "factors": {
        # 八类因子权重（缺数据子项剔除后重归一化）
        "weights": {
            "usd_dollar": 0.18,
            "real_rate": 0.22,
            "geopolitics": 0.10,
            "fund_flow": 0.12,
            "central_bank": 0.10,
            "policy_event": 0.08,
            "technical": 0.12,
            "correlated_assets": 0.08,
        },
    },
    "knowledge_base": {
        "enabled": True,
        "db_path": "",
    },
    "output": {
        "dir": "",
        "filename_prefix": "gold_report",
    },
    "report": {
        "depth": "standard",     # quick / standard / deep
    },
    # v1.4.0 数据获取权限与频率约束（data_acquire.py 真实读取）
    "data_access": {
        "enabled_source_types": ["api", "database", "file", "web"],
        "allowed_hosts": [],
        "allowed_roots": [],
        "min_interval_sec": 0.5,
        "max_rows": 10000,
        "web_text_chars": 4000,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并（override 优先，None 值不覆盖）。"""
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        elif v is not None:
            out[k] = v
    return out


def load_config(force: bool = False) -> dict:
    """加载 config.yaml 并与默认值合并（同进程 mtime 记忆化）。"""
    global _CFG_MEMO
    try:
        mtime = CONFIG_PATH.stat().st_mtime if CONFIG_PATH.exists() else 0.0
    except OSError:
        mtime = 0.0
    if not force and _CFG_MEMO.get("mtime") == mtime and "cfg" in _CFG_MEMO:
        return _CFG_MEMO["cfg"]
    cfg: dict = {}
    if CONFIG_PATH.exists():
        try:
            import yaml
            cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        except Exception:
            try:
                cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                cfg = {}
    merged = _deep_merge(_DEFAULTS, cfg if isinstance(cfg, dict) else {})
    _CFG_MEMO = {"mtime": mtime, "cfg": merged}
    return merged


_CFG_MEMO: dict = {}


# ---------------------------------------------------------------------------
# 路径解析（每次调用时读环境变量，保证测试 monkeypatch.setenv 生效）
# ---------------------------------------------------------------------------

def resolve_cache_dir(cfg: Optional[dict] = None) -> Path:
    env = os.environ.get("GOLD_ADVISOR_CACHE_DIR")
    if env:
        return Path(env)
    c = (cfg or {}).get("data_source", {}).get("cache_dir") or ""
    if c:
        return Path(c)
    return Path(tempfile.gettempdir()) / "gold-advisor" / "cache"


def resolve_state_dir() -> Path:
    """kb 同步状态/预测跟踪等可写状态目录。"""
    env = os.environ.get("GOLD_ADVISOR_STATE_DIR")
    if env:
        return Path(env)
    home = Path(tempfile.gettempdir()) / "gold-advisor" / "state"
    try:
        real = Path.home() / ".gold-advisor" / "state"
        real.mkdir(parents=True, exist_ok=True)
        return real
    except OSError:
        return home


def resolve_db_path(cfg: Optional[dict] = None) -> Path:
    env = os.environ.get("GOLD_ADVISOR_DB_PATH")
    if env:
        return Path(env)
    c = (cfg or load_config()).get("knowledge_base", {}).get("db_path") or ""
    if c:
        return Path(c)
    return Path.home() / ".gold-advisor" / "db" / "gold_history.db"


def resolve_output_dir(cfg: Optional[dict] = None) -> Path:
    env = os.environ.get("GOLD_ADVISOR_OUTPUT_DIR")
    if env:
        return Path(env)
    c = (cfg or load_config()).get("output", {}).get("dir") or ""
    if c:
        p = Path(c).expanduser()
        # 相对路径按 CWD 解析（原实现拼到 SKILL_DIR，等于默认把二进制
        # 写进 skill 包——上传系统会拒收 docx/pdf/pptx）
        if not p.is_absolute():
            p = Path.cwd() / p
        return p
    return Path.home() / ".gold-advisor" / "outputs"


def assert_output_path_allowed(path: Path) -> Path:
    """守卫：二进制产物禁止写进 skill 包目录。

    skill 包会被上传/分发，docx/pdf/pptx 落在包内会被上传系统拒收。
    命中时抛 ValueError 并给出正确落点提示。
    """
    try:
        resolved = Path(path).expanduser().resolve()
        skill = SKILL_DIR.resolve()
    except OSError:
        return Path(path)
    try:
        resolved.relative_to(skill)
    except ValueError:
        return resolved
    raise ValueError(
        f"拒绝把二进制产物写入 skill 包目录: {resolved}\n"
        f"请改用用户目录，例如 ~/.gold-advisor/outputs/ "
        f"（可设环境变量 GOLD_ADVISOR_OUTPUT_DIR），"
        f"或用 --out 指定包外绝对路径。")


def net_config(cfg: Optional[dict] = None) -> dict:
    c = (cfg or load_config()).get("data_source", {})
    try:
        retry = max(1, int(c.get("retry", 3) or 3))
    except (TypeError, ValueError):
        retry = 3
    try:
        timeout = max(1, int(c.get("timeout", 10) or 10))
    except (TypeError, ValueError):
        timeout = 10
    return {"retry": retry, "timeout": timeout}
