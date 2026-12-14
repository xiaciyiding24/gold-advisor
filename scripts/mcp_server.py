#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gold-advisor MCP Server (stdio)
===============================
把本技能的黄金投研能力（标的行情/八因子/多模型预测/长周期/回测/预测存证/
跟进校准/每日例行/报告/配置）封装为 MCP 工具，供支持 Model Context Protocol
的 agent 以工具形式直接调用。

设计原则
--------
- 零明文密钥：get_config_summary 输出前对所有凭证类字段做脱敏，绝不外泄。
- 懒加载：每个工具在函数体内 import gold_advisor 子模块，单模块异常只影响该工具。
- 优雅降级：任何异常都转成结构化 JSON（error/hint/ok=False），绝不崩溃、绝不阻塞
  其余工具；离线由 GOLD_ADVISOR_OFFLINE / sample 兜底，不在此重复实现。
- stdout 静默：底层 CLI/管线大量 print 报告，stdio MCP 通道占用 stdout，所有委托
  调用一律用 _silent() 捕获，只回传结构化 JSON；stderr 不吞（保留诊断出口）。

启动
----
    python scripts/mcp_server.py            # 以 stdio 协议启动 MCP Server
    python scripts/mcp_server.py check      # 自检（不依赖 mcp 包）
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import traceback
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
sys.path.insert(0, str(SKILL_DIR))

try:
    from gold_advisor import VERSION
except Exception:  # noqa: BLE001 包不可导入时降级（自检仍要能跑）
    VERSION = "unknown"


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
@contextlib.contextmanager
def _silent():
    """委托调用底层脚本时吞掉其 print 输出（stdio MCP 通道保护）。

    只重定向 stdout——stderr 不属于 JSON-RPC 通道，把它一并吞掉会丢掉
    底层调用的全部诊断信息（历史坑）。用 redirect_stdout 的 per-call
    语义，无需加锁，不会引入死锁。
    """
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield buf


def _dep_hint(module: str, pip_name: str = "") -> str:
    base = "缺少依赖 " + str(module) + "（可选增强能力）"
    return base + ("，安装：pip install " + str(pip_name) if pip_name else "")


def _missing(err, hint: str = "") -> dict:
    """结构化错误：异常类型名 + 最后 3 层栈帧（不把整栈塞进 JSON-RPC）。"""
    out = {"error": str(err), "ok": False,
           "error_type": type(err).__name__}
    tb = getattr(err, "__traceback__", None)
    if tb is not None:
        frames = traceback.extract_tb(tb)
        if frames:
            out["traceback"] = "".join(
                traceback.format_list(frames[-3:])).strip()
    if hint:
        out["hint"] = hint
    return out


def _guarded(fn, *args, **kwargs):
    """执行委托调用，异常统一转结构化错误。"""
    try:
        with _silent():
            return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        return _missing(e)


def _split_iids(instruments: str) -> list:
    if instruments:
        return [x.strip().upper() for x in instruments.split(",") if x.strip()]
    return []


def _main_iids() -> list:
    import gold_advisor.instruments as inst
    return [i["id"] for i in inst.list_instruments()]


def _split_list(s: str) -> list:
    return [x.strip() for x in s.split(",") if x.strip()]


# ===========================================================================
# (A) 标的与行情
# ===========================================================================
def list_instruments(category: str = "", main_only: bool = False,
                     include_supporting: bool = False) -> dict:
    """列出可分析标的（可按类别过滤 / 仅主力 / 含辅助标的）。"""
    def run():
        import gold_advisor.instruments as inst
        items = inst.list_instruments(category=category or None,
                                      main_only=main_only,
                                      include_supporting=include_supporting)
        return {"ok": True, "count": len(items), "instruments": items}
    return _guarded(run)


def get_quote(instrument: str = "GC") -> dict:
    """拉取单标的实时/最新报价（离线自动降级 sample）。"""
    def run():
        import gold_advisor.data_prices as prices
        q = prices.fetch_quote(instrument.strip().upper())
        if not q:
            return {"ok": False, "iid": instrument,
                    "error": "无可用报价（可能离线且无样本）"}
        return {"ok": True, **q}
    return _guarded(run)


def get_history(instrument: str = "GC", days: int = 250,
                preview: int = 5) -> dict:
    """获取历史行情摘要（含数据源、区间首尾与样本行，避免整段大数组）。"""
    def run():
        import gold_advisor.data_prices as prices
        r = prices.fetch_history(instrument.strip().upper(), days=days)
        rows = r.get("rows") or []
        n = max(1, min(preview or 5, 50))
        return {"ok": True, "iid": r.get("iid") or instrument.upper(),
                "name": r.get("name", ""), "source": r.get("source", ""),
                "as_of": r.get("as_of", ""), "count": len(rows),
                "first": rows[0] if rows else None,
                "head": rows[:n], "tail": rows[-n:]}
    return _guarded(run)


def get_factor_scores(instrument: str = "GC") -> dict:
    """计算八因子得分与信号（total/signal/data_coverage/factors）。"""
    def run():
        import gold_advisor.factors_engine as engine
        return {"ok": True, **engine.score_all(instrument.strip().upper())}
    return _guarded(run)


# ===========================================================================
# (B) 分析与预测
# ===========================================================================
def analyze(instruments: str = "", horizons: str = "", mc_paths: int = 0,
            save: bool = False, pm_view_json: str = "") -> dict:
    """多标的完整预测（数据→因子→多模型→判断层→存证）。

    instruments 空则分析全部主力标的；horizons 逗号分隔（空=全部周期）；
    pm_view_json 为判断层结构化观点 JSON（可选）。
    """
    def run():
        from gold_advisor import pipeline
        iids = _split_iids(instruments) or _main_iids()
        kwargs = {"save": save}
        if horizons:
            kwargs["horizons"] = _split_list(horizons)
        if mc_paths:
            kwargs["mc_paths"] = mc_paths
        if pm_view_json and pm_view_json.strip():
            kwargs["pm_view"] = json.loads(pm_view_json)
        res = pipeline.analyze_batch(iids, **kwargs)
        return {"ok": all(v.get("ok") for v in res.values()) if res else False,
                "results": res}
    return _guarded(run)


def _lh_run(span: str, use_live_splice: bool) -> dict:
    import gold_advisor.data_long_history as lh
    return {"ok": True, **lh.analyze_span(span=span, use_live_splice=use_live_splice)}


def analyze_long_history(span: str = "200y",
                         use_live_splice: bool = False) -> dict:
    """超长周期（如 200 年）历史金价统计分析（缺数据集时返回结构化提示）。"""
    return _guarded(_lh_run, span, use_live_splice)


# ===========================================================================
# (C) 预测存证与跟进
# ===========================================================================
def hit_stats(instrument: str = "", horizon: str = "") -> dict:
    """预测命中率统计（可按标的/周期过滤）。"""
    def run():
        import gold_advisor.kb_forecast_store as fs
        return {"ok": True, **fs.hit_stats(iid=instrument.upper() or None,
                                           horizon=horizon or None)}
    return _guarded(run)


def recent_forecasts(limit: int = 20, instrument: str = "") -> dict:
    """列出最近的预测存证记录。"""
    def run():
        import gold_advisor.kb_forecast_store as fs
        rows = fs.recent_forecasts(limit=limit, iid=instrument.upper() or None)
        return {"ok": True, "count": len(rows), "forecasts": rows}
    return _guarded(run)


def due_forecasts(instrument: str = "") -> dict:
    """列出到期应复盘但尚未结算的预测。"""
    def run():
        import gold_advisor.kb_forecast_store as fs
        rows = fs.due_forecasts(iid=instrument.upper() or None)
        return {"ok": True, "count": len(rows), "due": rows}
    return _guarded(run)


def backtest(instrument: str = "GC", horizon: str = "", folds: int = 6,
             models: str = "technical,arima,ensemble",
             refresh: bool = False) -> dict:
    """对本地历史行情做多模型 × 多周期回测矩阵。"""
    def run():
        import gold_advisor.data_price_store as ps
        import gold_advisor.models_backtest as bt
        from gold_advisor.models_horizons import ORDER
        iid = instrument.strip().upper()
        ps.merge_with_live(iid, refresh=refresh)
        closes = [r["close"] for r in ps.get_history(iid)
                  if r.get("close") is not None]
        if len(closes) < 30:
            return {"ok": False, "iid": iid,
                    "error": "历史数据不足（%d 条），无法回测" % len(closes),
                    "hint": "先运行 daily/fetch 联网补充行情"}
        horizons = _split_list(horizon) if (horizon and horizon != "all") else ORDER
        model_tuple = tuple(_split_list(models)) or ("technical", "arima", "ensemble")
        report = bt.backtest_report(closes, folds=folds, horizons=horizons,
                                    models=model_tuple)
        return {"ok": True, "iid": iid, "n": len(closes), "matrix": report}
    return _guarded(run)


def followup(instruments: str = "", auto: bool = True) -> dict:
    """跟进分析：自动复盘到期预测 + 命中率 + 校准。"""
    def run():
        import gold_advisor.kb_followup as fu
        iids = _split_iids(instruments) or None
        return {"ok": True, **fu.followup_summary(iids=iids, auto=auto)}
    return _guarded(run)


def daily_status() -> dict:
    """只读每日例行状态：数据覆盖 + 到期预测 + 总体命中率（不联网）。"""
    def run():
        import gold_advisor.data_price_store as ps
        import gold_advisor.kb_forecast_store as fs
        coverage = ps.coverage()
        due = fs.due_forecasts()
        stats = fs.hit_stats()
        return {"ok": True, "coverage": coverage, "pending_due": len(due),
                "hit_stats": stats}
    return _guarded(run)


# ===========================================================================
# (D) 报告与配置
# ===========================================================================
def generate_report(fmt: str = "word", depth: str = "",
                    instruments: str = "",
                    include_charts: bool = True) -> dict:
    """生成分析报告（word/pdf/ppt），产物写到用户输出目录，不入技能包。"""
    def run():
        try:
            from gold_advisor import reports_builder as rb
        except ImportError as e:  # 报告导出重依赖
            return _missing(e, _dep_hint(str(e)))
        iids = _split_iids(instruments) or None
        paths = rb.build_report(fmt=fmt, depth=depth or None,
                                instruments=iids, include_charts=include_charts)
        return {"ok": True, "outputs": [str(p) for p in paths]}
    return _guarded(run)


# 凭证键名黑名单：要求完整词或 _/- 分隔边界（子串匹配会误伤
# capital/rapid/spinal 等正常键——旧表里的 "api" 就是这么错的）。
_SECRET_KEY_RE = re.compile(
    r"(?:^|[_\-])(?:token|secret|password|passwd|passphrase|pwd|pass|"
    r"api[_-]?key|apikey|auth|authorization|bearer|credential|cookie|"
    r"session|session[_-]?id|jwt|signature|private)(?:$|[_\-])")


def _is_secret_key(key) -> bool:
    """键名是否属于凭证类（大小写不敏感，边界敏感）。"""
    return bool(_SECRET_KEY_RE.search(str(key).lower()))


def _redact(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if _is_secret_key(k):
                out[k] = "***REDACTED***"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(node, list):
        return [_redact(x) for x in node]
    return node


def acquire_data(source_type: str = "api", method: str = "", instrument: str = "GC",
                 kind: str = "history", days: int = 250, url: str = "",
                 path: str = "", sql: str = "") -> dict:
    """v1.4.0 获取数据：从 api/database/file/web 四类来源取数（只读+限流+白名单）。"""
    def run():
        from gold_advisor import data_acquire as da
        return da.acquire(source_type, method=method, instrument=instrument,
                          kind=kind, days=days, url=url, path=path, sql=sql)
    return _guarded(run)


def build_analysis_report(rows: str = "", instrument: str = "",
                          source_type: str = "", source: str = "",
                          data_quality: str = "", as_of: str = "",
                          fmt: str = "text") -> dict:
    """v1.4.0 生成分析报告：四段式（概览/指标/趋势异常/结论建议），rows 为 JSON 字符串。"""
    def run():
        from gold_advisor import analysis_report as ar
        parsed = []
        if rows:
            try:
                parsed = json.loads(rows)
            except Exception as e:  # noqa: BLE001
                return _missing(e, "rows 必须是 JSON 数组字符串")
        return ar.build_analysis_report(parsed, instrument=instrument,
                                        source_type=source_type, source=source,
                                        data_quality=data_quality, as_of=as_of,
                                        fmt=fmt)
    return _guarded(run)


def get_config_summary() -> dict:
    """返回当前生效配置（已对所有凭证类字段脱敏）。"""
    def run():
        import gold_advisor.config as cfg
        merged = cfg.load_config()
        return {"ok": True, "version": VERSION, "config": _redact(merged)}
    return _guarded(run)


# ---------------------------------------------------------------------------
TOOL_DEFS = [
    ("list_instruments", list_instruments),
    ("get_quote", get_quote),
    ("get_history", get_history),
    ("get_factor_scores", get_factor_scores),
    ("analyze", analyze),
    ("analyze_long_history", analyze_long_history),
    ("hit_stats", hit_stats),
    ("recent_forecasts", recent_forecasts),
    ("due_forecasts", due_forecasts),
    ("backtest", backtest),
    ("followup", followup),
    ("daily_status", daily_status),
    ("generate_report", generate_report),
    ("get_config_summary", get_config_summary),
    ("acquire_data", acquire_data),
    ("build_analysis_report", build_analysis_report),
]

TOOL_NAMES = [name for name, _ in TOOL_DEFS]
TOOL_COUNT = len(TOOL_DEFS)

_MODULES = ("instruments", "data_prices", "factors_engine", "pipeline",
            "data_long_history", "kb_forecast_store", "kb_followup",
            "models_backtest", "config", "data_acquire", "analysis_report")


def build_server():
    """创建并返回已注册全部工具的 FastMCP server。mcp 包缺失时抛 ImportError。"""
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("gold-advisor")
    for name, fn in TOOL_DEFS:
        server.add_tool(fn, name=name,
                        description=(fn.__doc__ or name).strip().splitlines()[0])
    return server


def self_check() -> dict:
    """不依赖 mcp 包的自检：工具数量/清单、gold_advisor 子模块可导入性。"""
    result = {"version": VERSION, "tool_count": TOOL_COUNT, "tools": TOOL_NAMES,
              "mcp_available": False, "module_import": {}}
    try:
        import mcp  # noqa: F401
        from mcp.server.fastmcp import FastMCP  # noqa: F401
        result["mcp_available"] = True
    except ImportError:
        result["mcp_available"] = False
    for mod in _MODULES:
        try:
            __import__("gold_advisor." + mod)
            result["module_import"][mod] = "ok"
        except Exception as e:  # noqa: BLE001
            result["module_import"][mod] = "FAIL: " + str(e)
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("check", "--check", "-c"):
        print(json.dumps(self_check(), ensure_ascii=False, indent=2))
        return 0
    try:
        server = build_server()
    except ImportError:
        sys.stderr.write("缺少 mcp 包，无法启动 stdio server。安装：pip install mcp\n")
        sys.stderr.write("自检（不依赖 mcp）：python scripts/mcp_server.py check\n")
        return 1
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
