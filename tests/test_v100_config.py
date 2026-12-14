#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 配置加载测试。"""
import gold_advisor.config as config


def setup_function(fn):
    config._CFG_MEMO = {}


def test_defaults_when_no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "nope.yaml")
    cfg = config.load_config(force=True)
    assert cfg["data_source"]["cache_ttl"] == 600
    assert cfg["data_source"]["use_local_store"] is True
    assert cfg["forecast"]["mc_paths"] == 2000
    assert abs(sum(cfg["factors"]["weights"].values()) - 1.0) < 1e-6
    assert len(cfg["factors"]["weights"]) == 8


def test_no_dead_keys_in_defaults():
    """死键（代码从不读取）不得再出现在默认配置里——用户会误以为可调。"""
    cfg = config.load_config(force=True)
    assert "backend" not in cfg["data_source"]
    assert "horizons" not in cfg["forecast"]
    assert "ci_levels" not in cfg["forecast"]
    assert "auto_sync" not in cfg["knowledge_base"]
    assert "include_charts" not in cfg["output"]


def test_yaml_override_and_merge(monkeypatch, tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "data_source:\n  cache_ttl: 123\n  use_local_store: false\n"
        "factors:\n  weights:\n    real_rate: 0.5\n",
        encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    cfg = config.load_config(force=True)
    assert cfg["data_source"]["cache_ttl"] == 123
    assert cfg["data_source"]["use_local_store"] is False
    # 深合并：未覆盖的因子键保留默认
    assert cfg["factors"]["weights"]["real_rate"] == 0.5
    assert cfg["factors"]["weights"]["usd_dollar"] == 0.18
    # 其他节不丢
    assert cfg["forecast"]["mc_paths"] == 2000


def test_invalid_yaml_falls_back_to_defaults(monkeypatch, tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(":::: not yaml {{{", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    cfg = config.load_config(force=True)
    assert cfg["data_source"]["cache_ttl"] == 600
    assert cfg["forecast"]["mc_paths"] == 2000


def test_memoization(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "nope.yaml")
    a = config.load_config(force=True)
    b = config.load_config()
    assert a is b


def test_env_overrides_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("GOLD_ADVISOR_CACHE_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("GOLD_ADVISOR_STATE_DIR", str(tmp_path / "s"))
    monkeypatch.setenv("GOLD_ADVISOR_DB_PATH", str(tmp_path / "d" / "x.db"))
    monkeypatch.setenv("GOLD_ADVISOR_OUTPUT_DIR", str(tmp_path / "o"))
    assert config.resolve_cache_dir() == tmp_path / "c"
    assert config.resolve_state_dir() == tmp_path / "s"
    assert config.resolve_db_path() == tmp_path / "d" / "x.db"
    assert config.resolve_output_dir() == tmp_path / "o"


def test_output_default_in_user_home(monkeypatch):
    for v in ("GOLD_ADVISOR_OUTPUT_DIR",):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(config, "_CFG_MEMO", {})
    out = config.resolve_output_dir()
    assert ".gold-advisor" in str(out)
    assert str(out).endswith("outputs")


def test_db_path_default(monkeypatch):
    monkeypatch.delenv("GOLD_ADVISOR_DB_PATH", raising=False)
    config._CFG_MEMO = {}
    p = config.resolve_db_path()
    assert ".gold-advisor" in str(p) and p.name == "gold_history.db"


def test_net_config_bounds(monkeypatch, tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("data_source:\n  retry: 0\n  timeout: -5\n",
                 encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", p)
    nc = config.net_config(config.load_config(force=True))
    assert nc["retry"] >= 1 and nc["timeout"] >= 1
