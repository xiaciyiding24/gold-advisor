#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一数据获取入口（data_acquire.py）— v1.4.0 新增核心功能。

独立、可单独调用的数据获取层，与原 `fetch` / `fetch_history` 完全解耦：
原链路保持不变，本模块在其之上提供"四类来源 + 统一参数 + 统一结果"。

来源类型（source_type）
----------------------
api       公开 HTTP API（含内置行情后端：东财/新浪/腾讯/yfinance 等，
          通过 data_prices.fetch_history / fetch_quote 访问）；
          也支持传 url 直接 GET 一个 JSON 接口。
database  本地 SQLite 价格库（daily 例行累积）及任意只读 SQLite 查询。
file      用户提供的本地 CSV / JSON 文件（只读，路径受白名单约束）。
web       网页抓取（HTML 文本抽取，只读，域名受白名单约束）。

获取方式
--------
统一函数 `acquire(source_type=..., **params)`；每种来源支持的方式见
`SOURCE_METHODS`。所有方式最终返回同一结构（见下）。

触发条件（何时用本模块）
-----------------------
- 用户说"获取数据 / 拉数据 / 导入数据 / 抓数据 / 从 API|数据库|文件|网页 取数"；
- 用户给出具体文件路径、URL 或 SQL，要求"读进来看看"；
- 分析前需要显式指定数据来源、或需要读取非行情类辅助数据。
常规的"金价预测/走势分析"仍走原 `analyze` 流程，无需改用本模块。

统一返回结构（永远可 JSON 序列化，异常不抛出）
----------------------------------------------
{
  ok, source_type, source, method, rows, columns, row_count,
  data_quality, as_of, warnings, errors, empty_reason, meta
}
空数据：ok=False + rows=[] + empty_reason 明确说明原因，调用方据此提示用户，
绝不返回编造数据。

约束
----
- 权限：file 路径须落在 config.data_access.allowed_roots（默认用户主目录与
  系统临时目录）内；web/api 主机须在 allowed_hosts 白名单内；每个来源类型
  可用 enabled_source_types 关停。
- 频率：模块级按主机/路径的最小间隔 min_interval_sec 节流（与后端自带节流
  叠加，不覆盖原后端）；max_rows 限制单次返回行数防止大对象。
- 只读：本模块不写任何文件，不修改 skill 包；二进制输入直接拒绝。
"""
from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from gold_advisor import config

# 来源类型与方法映射（文档与 CLI 校验共用）
SOURCE_TYPES = ("api", "database", "file", "web")
SOURCE_METHODS = {
    "api": ("market_backend", "http_get_json"),
    "database": ("local_price_store", "sqlite_query"),
    "file": ("read_csv", "read_json"),
    "web": ("http_get_text",),
}

# 模块级节流状态：key -> 上次调用时间戳（与后端自带节流叠加）
_LAST_CALL: dict = {}


def _access_config() -> dict:
    return (config.load_config().get("data_access") or {})


def _throttle(key: str) -> None:
    """按 key 施加最小调用间隔；配置 min_interval_sec<=0 时不节流。"""
    interval = float(_access_config().get("min_interval_sec") or 0)
    if interval <= 0:
        return
    now = time.monotonic()
    last = _LAST_CALL.get(key)
    if last is not None and now - last < interval:
        time.sleep(interval - (now - last))
    _LAST_CALL[key] = time.monotonic()


def _allowed_source(source_type: str) -> Optional[str]:
    enabled = _access_config().get("enabled_source_types")
    if enabled and source_type not in enabled:
        return f"来源类型 {source_type} 已在配置中禁用"
    if source_type not in SOURCE_TYPES:
        return f"未知来源类型 {source_type}（可用：{','.join(SOURCE_TYPES)}）"
    return None


def _allowed_host(url: str) -> Optional[str]:
    """域名白名单校验；白名单为空表示允许全部（配合节流与只读纪律）。"""
    hosts = _access_config().get("allowed_hosts") or []
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return "URL 缺少有效主机名"
    if hosts and not any(host == h.lower() or host.endswith("." + h.lower())
                         for h in hosts):
        return f"主机 {host} 不在 allowed_hosts 白名单内"
    return None


def _allowed_path(path: str) -> Optional[str]:
    """路径白名单与存在性校验，禁止读取 skill 包内的文件。"""
    try:
        p = Path(path).expanduser().resolve()
    except Exception as e:  # noqa: BLE001
        return f"路径解析失败: {e}"
    skill_dir = Path(config.SKILL_DIR).resolve()
    if p == skill_dir or skill_dir in p.parents:
        return "禁止读取 skill 包内文件"
    roots = [Path(r).expanduser().resolve() for r in
             (_access_config().get("allowed_roots") or [])]
    if roots and not any(p == r or r in p.parents for r in roots):
        return "路径不在 allowed_roots 白名单内"
    if not p.is_file():
        return f"文件不存在或不是普通文件: {p}"
    return None


def _limit(rows: list) -> list:
    cap = int(_access_config().get("max_rows") or 10000)
    return rows[:max(1, cap)]


def _result(source_type: str, source: str, method: str, rows: list,
            *, data_quality: str = "live", as_of: str = "",
            warnings: Optional[list] = None, errors: Optional[list] = None,
            empty_reason: str = "", meta: Optional[dict] = None) -> dict:
    rows = _limit(list(rows or []))
    ok = bool(rows) and not empty_reason
    out = {
        "ok": ok,
        "source_type": source_type,
        "source": source,
        "method": method,
        "rows": rows,
        "columns": sorted({k for r in rows if isinstance(r, dict) for k in r}),
        "row_count": len(rows),
        "data_quality": data_quality if ok else "none",
        "as_of": as_of,
        "warnings": list(warnings or []),
        "errors": list(errors or []),
        "empty_reason": empty_reason if not ok else "",
        "meta": dict(meta or {}),
    }
    return out


def _norm_rows(data: Any) -> list:
    """把 dict/list/嵌套对象归一成行列表。"""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("rows", "data", "items", "list", "records"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
        return [data]
    return []


# ---------------------------------------------------------------------------
# api
# ---------------------------------------------------------------------------
def _from_market_backend(params: dict) -> dict:
    """内置行情后端：复用 data_prices，不改动原链路。"""
    from gold_advisor import data_prices as prices
    iid = str(params.get("instrument") or "GC").upper()
    kind = str(params.get("kind") or "history")
    if kind == "quote":
        q = prices.fetch_quote(iid)
        rows = [q] if q else []
        return _result("api", f"market_backend:{iid}", "market_backend", rows,
                       data_quality="live", as_of=str(q.get("date", "")) if q else "")
    r = prices.fetch_history(iid, days=int(params.get("days") or 250),
                             refresh=bool(params.get("refresh")))
    rows = r.get("rows") or []
    return _result("api", r.get("source") or f"market_backend:{iid}",
                   "market_backend", rows,
                   data_quality=r.get("data_quality") or "none",
                   as_of=str(r.get("as_of") or ""),
                   warnings=[prices.quality_warning(
                       r.get("data_quality") or "none", r.get("source") or "")],
                   errors=list(r.get("backend_errors") or []),
                   empty_reason="行情后端均未返回数据" if not rows else "",
                   meta={"instrument": iid, "name": r.get("name"),
                         "currency": r.get("currency")})


def _from_http_json(params: dict) -> dict:
    url = str(params.get("url") or "")
    host_err = _allowed_host(url)
    if host_err:
        return _result("api", url, "http_get_json", [], errors=[host_err],
                       empty_reason=host_err)
    _throttle("api:" + (urlparse(url).hostname or url))
    from gold_advisor.errors import http_get_text
    text = http_get_text(url, timeout=config.net_config()["timeout"])
    try:
        data = json.loads(text)
    except Exception as e:  # noqa: BLE001
        return _result("api", url, "http_get_json", [], errors=[f"JSON 解析失败: {e}"],
                       empty_reason="接口返回内容不是合法 JSON")
    rows = _norm_rows(data)
    return _result("api", url, "http_get_json", rows,
                   empty_reason="接口返回中无可识别的行数据" if not rows else "",
                   meta={"url": url})


# ---------------------------------------------------------------------------
# database
# ---------------------------------------------------------------------------
def _from_local_store(params: dict) -> dict:
    from gold_advisor import data_price_store as store
    iid = str(params.get("instrument") or "GC").upper()
    try:
        rows = store.get_history(iid, limit=int(params.get("days") or 250))
    except Exception as e:  # noqa: BLE001
        return _result("database", "local_store", "local_price_store", [],
                       errors=[f"本地价格库读取失败: {e}"],
                       empty_reason="本地价格库不可用")
    return _result("database", "local_store", "local_price_store", rows or [],
                   data_quality="local",
                   warnings=["本地价格库为 daily 例行的历史累积，非实时行情"],
                   empty_reason="本地价格库无该标的记录" if not rows else "",
                   meta={"instrument": iid})


def _from_sqlite_query(params: dict) -> dict:
    path = str(params.get("path") or "")
    err = _allowed_path(path)
    if err:
        return _result("database", path, "sqlite_query", [], errors=[err],
                       empty_reason=err)
    sql = str(params.get("sql") or "").strip()
    if not sql.lower().startswith("select"):
        return _result("database", path, "sqlite_query", [],
                       errors=["仅允许只读 SELECT 查询"],
                       empty_reason="SQL 必须是 SELECT 语句")
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            con.row_factory = sqlite3.Row
            cur = con.execute(sql)
            rows = [dict(r) for r in cur.fetchmany(
                int(_access_config().get("max_rows") or 10000))]
            columns = [d[0] for d in (cur.description or [])]
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        return _result("database", path, "sqlite_query", [],
                       errors=[f"SQLite 查询失败: {e}"],
                       empty_reason="SQL 执行失败")
    return _result("database", path, "sqlite_query", rows,
                   data_quality="local", empty_reason="查询返回 0 行" if not rows else "",
                   meta={"sql": sql, "columns": columns})


# ---------------------------------------------------------------------------
# file
# ---------------------------------------------------------------------------
def _from_file(params: dict) -> dict:
    path = str(params.get("path") or "")
    err = _allowed_path(path)
    if err:
        return _result("file", path, "read_file", [], errors=[err], empty_reason=err)
    ext = Path(path).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".docx", ".xlsx", ".pptx"):
        return _result("file", path, "read_file", [],
                       errors=["不支持二进制文件（平台禁止上传二进制）"],
                       empty_reason="二进制文件不受支持")
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except Exception as e:  # noqa: BLE001
        return _result("file", path, "read_file", [], errors=[f"文件读取失败: {e}"],
                       empty_reason="文件不可读或编码非 UTF-8")
    if ext == ".csv":
        method = "read_csv"
        try:
            rows = list(csv.DictReader(io.StringIO(text)))
            rows = [dict(r) for r in rows if any((v or "").strip() for v in r.values())]
        except Exception as e:  # noqa: BLE001
            return _result("file", path, method, [], errors=[f"CSV 解析失败: {e}"],
                           empty_reason="CSV 解析失败")
    elif ext == ".json":
        method = "read_json"
        try:
            rows = _norm_rows(json.loads(text))
        except Exception as e:  # noqa: BLE001
            return _result("file", path, method, [], errors=[f"JSON 解析失败: {e}"],
                           empty_reason="JSON 解析失败")
    else:
        return _result("file", path, "read_file", [],
                       errors=[f"不支持的文件类型 {ext}（仅 csv/json）"],
                       empty_reason="仅支持 .csv 与 .json")
    return _result("file", path, method, rows, data_quality="local",
                   empty_reason="文件内无有效数据行" if not rows else "",
                   meta={"path": path, "bytes": len(text.encode("utf-8"))})


# ---------------------------------------------------------------------------
# web
# ---------------------------------------------------------------------------
def _from_web(params: dict) -> dict:
    url = str(params.get("url") or "")
    err = _allowed_host(url)
    if err:
        return _result("web", url, "http_get_text", [], errors=[err], empty_reason=err)
    _throttle("web:" + (urlparse(url).hostname or url))
    from gold_advisor.errors import http_get_text
    text = (http_get_text(url, timeout=config.net_config()["timeout"]) or "").strip()
    if not text:
        return _result("web", url, "http_get_text", [],
                       empty_reason="网页返回空内容")
    # 抽取纯文本（去脚本/样式/标签），仅保留可读正文片段
    import re
    cleaned = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    limit = int(_access_config().get("web_text_chars") or 4000)
    rows = [{"url": url, "text": cleaned[:limit]}] if cleaned else []
    return _result("web", url, "http_get_text", rows, data_quality="live",
                   empty_reason="网页无可读正文" if not rows else "",
                   warnings=["网页内容为文本抽取结果，需人工核实时效与来源"],
                   meta={"url": url, "chars": len(cleaned)})


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------
def acquire(source_type: str = "api", *, method: str = "", **params) -> dict:
    """统一数据获取入口；任何异常都转成结构化结果，不抛出。

    参数（全部可选，按来源类型取用）
    --------------------------------
    source_type  api / database / file / web
    method       来源支持的方式；留空用默认方式
    instrument   标的 ID（api.market_backend / database.local_price_store）
    kind         history(默认) / quote（api.market_backend）
    days         回看自然日 / 行数
    refresh      是否绕过缓存（api.market_backend）
    url          HTTP 接口或网页地址（api.http_get_json / web）
    path         本地文件 / SQLite 库路径（file / database.sqlite_query）
    sql          只读 SELECT（database.sqlite_query）
    """
    source_type = str(source_type or "api").lower()
    denied = _allowed_source(source_type)
    if denied:
        return _result(source_type, "", "none", [], errors=[denied], empty_reason=denied)

    methods = SOURCE_METHODS[source_type]
    method = str(method or methods[0]).lower()
    if method not in methods:
        return _result(source_type, "", method, [],
                       errors=[f"{source_type} 不支持方式 {method}（可用：{','.join(methods)}）"],
                       empty_reason="不支持的获取方式")

    handlers = {
        ("api", "market_backend"): _from_market_backend,
        ("api", "http_get_json"): _from_http_json,
        ("database", "local_price_store"): _from_local_store,
        ("database", "sqlite_query"): _from_sqlite_query,
        ("file", "read_csv"): _from_file,
        ("file", "read_json"): _from_file,
        ("web", "http_get_text"): _from_web,
    }
    try:
        return handlers[(source_type, method)](params)
    except Exception as e:  # noqa: BLE001 异常一律结构化
        return _result(source_type, str(params.get("url") or params.get("path") or ""),
                       method, [], errors=[f"{type(e).__name__}: {e}"],
                       empty_reason="数据获取过程发生异常")


def capability_matrix() -> dict:
    """返回来源类型/方式/触发条件的机器可读说明（供 CLI/MCP/文档共用）。"""
    return {
        "source_types": {
            "api": {"methods": list(SOURCE_METHODS["api"]),
                    "trigger": "获取数据/拉数据/从API取数，或给出JSON接口URL"},
            "database": {"methods": list(SOURCE_METHODS["database"]),
                         "trigger": "从数据库/本地库取数，或给出.sqlite路径与SELECT"},
            "file": {"methods": list(SOURCE_METHODS["file"]),
                     "trigger": "从文件导入/读取CSV或JSON"},
            "web": {"methods": list(SOURCE_METHODS["web"]),
                    "trigger": "抓取网页/从网页提取文本，或给出网页URL"},
        },
        "constraints": {
            "enabled_source_types": _access_config().get("enabled_source_types"),
            "allowed_hosts": _access_config().get("allowed_hosts"),
            "allowed_roots": _access_config().get("allowed_roots"),
            "min_interval_sec": _access_config().get("min_interval_sec"),
            "max_rows": _access_config().get("max_rows"),
            "max_web_text_chars": _access_config().get("web_text_chars"),
        },
    }
