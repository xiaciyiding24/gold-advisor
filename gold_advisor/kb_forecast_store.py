#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预测存证与命中率跟踪（kb_forecast_store.py）

SQLite 存储:
  forecasts  每次预测的完整快照（可复现、可审计）
  outcomes   到期复盘结果（方向命中/失手 + 实现收益）
闭环: run_forecast → save_forecast → 到期 due_forecasts →
    resolve_forecast(实现价) → hit_stats 分周期分标的质量报告。

schema 演进: `PRAGMA user_version` 记录版本，老库启动时按「实际列集合」
补齐缺失列（ALTER TABLE ADD COLUMN，幂等）——CREATE TABLE IF NOT EXISTS
不会给已存在的旧表补列，缺列会让 INSERT 直接 OperationalError。
连接: 统一走 `_connect()`（WAL + 10s busy_timeout），`with` 块退出即关闭
句柄（sqlite3 原生 with 只提交不关闭）。
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional

from gold_advisor.config import resolve_db_path
from gold_advisor.models_horizons import HORIZON_DAYS

# ── schema 单一事实源 ──
# 表 → [(列名, 列定义)]：CREATE TABLE 与老库补列共用一份定义，避免漂移。
_SCHEMA_VERSION = 1

_TABLES: dict = {
    "forecasts": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("iid", "TEXT NOT NULL"),
        ("horizon", "TEXT NOT NULL"),
        ("as_of", "TEXT"),
        ("created_at", "TEXT NOT NULL"),
        ("mature_at", "TEXT NOT NULL"),
        ("spot", "REAL"),
        ("currency", "TEXT"),
        ("direction", "TEXT"),
        ("prob_up", "REAL"),
        ("expected_ret_pct", "REAL"),
        ("p10_pct", "REAL"),
        ("p50_pct", "REAL"),
        ("p90_pct", "REAL"),
        ("factor_total", "REAL"),
        ("confidence", "TEXT"),
        ("judgment", "TEXT"),
        ("model_json", "TEXT"),
    ],
    "outcomes": [
        ("forecast_id", "INTEGER PRIMARY KEY"),
        ("realized_spot", "REAL"),
        ("realized_date", "TEXT"),
        ("realized_ret_pct", "REAL"),
        ("hit", "INTEGER"),
    ],
    "backtest_stats": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("created_at", "TEXT NOT NULL"),
        ("iid", "TEXT"),
        ("horizon", "TEXT"),
        ("model", "TEXT"),
        ("n", "INTEGER"),
        ("hits", "INTEGER"),
        ("hit_rate", "REAL"),
        ("mae_pct", "REAL"),
    ],
}

_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_fc_iid_h ON forecasts(iid, horizon)",
]

_NOT_NULL_RE = re.compile(r"\s+NOT\s+NULL", re.IGNORECASE)


def _create_table_sql(table: str) -> str:
    cols = ",\n    ".join(f"{n} {d}" for n, d in _TABLES[table])
    return f"CREATE TABLE IF NOT EXISTS {table} (\n    {cols}\n);"


_TABLE_SQL = [_create_table_sql(t)
               for t in ("forecasts", "outcomes", "backtest_stats")]
_SCHEMA = "\n".join(_TABLE_SQL + _INDEXES)


def _alter_def(defn: str) -> str:
    """ALTER TABLE ADD COLUMN 不接受「无默认值的 NOT NULL」→ 去掉该约束。"""
    return _NOT_NULL_RE.sub("", defn)


class _Connection(sqlite3.Connection):
    """`with conn:` 退出时提交/回滚**并关闭句柄**。

    sqlite3 原生上下文管理器只负责事务，不关连接——长驻进程（MCP Server）
    会持续累积句柄，Windows 上还会锁住 db 文件。
    """

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def _apply_pragmas(conn: sqlite3.Connection) -> None:
    """WAL（并发读写）+ 10s 忙等待，避开默认 5s 锁超时。"""
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass  # 网络盘/并发占用下 WAL 不可用 → 退回默认日志模式


def _connect(db_path=None) -> sqlite3.Connection:
    p = resolve_db_path()
    if db_path is not None:
        from pathlib import Path
        p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0, factory=_Connection)
    conn.row_factory = sqlite3.Row
    _apply_pragmas(conn)
    return conn


# ── 老库迁移（幂等） ──

def _table_columns(conn: sqlite3.Connection, table: str) -> Optional[set]:
    """表列名集合；表不存在返回 None。"""
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.OperationalError:
        return None
    if not rows:
        return None
    return {r["name"] for r in rows}


def _add_column(conn: sqlite3.Connection, table: str, name: str,
                defn: str) -> None:
    """补列；并发下另一进程已补过则忽略（幂等）。"""
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {defn}")
    except sqlite3.OperationalError as e:
        if "duplicate column" not in str(e).lower():
            raise


def _rebuild_table(conn: sqlite3.Connection, table: str) -> None:
    """主键列缺失时 ALTER 加不了主键 → 重建表并搬运共有列。"""
    old = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    tmp = f"{table}__legacy"
    conn.execute(f"DROP TABLE IF EXISTS {tmp}")
    conn.execute(f"ALTER TABLE {table} RENAME TO {tmp}")
    conn.execute(_create_table_sql(table))
    shared = [n for n, _ in _TABLES[table] if n in old]
    if shared:
        collist = ", ".join(shared)
        conn.execute(f"INSERT INTO {table}({collist}) "
                     f"SELECT {collist} FROM {tmp}")
    conn.execute(f"DROP TABLE {tmp}")


def _migrate(conn: sqlite3.Connection) -> None:
    """按实际列集合补齐缺失列。

    user_version 为 0 但表已存在的老库同样处理：先探测列，再决定是否 ALTER。
    """
    for table, cols in _TABLES.items():
        existing = _table_columns(conn, table)
        if existing is None:
            continue  # 表不存在 → 已由 CREATE TABLE 建好
        for name, defn in cols:
            if name in existing:
                continue
            if "PRIMARY KEY" in defn.upper():
                _rebuild_table(conn, table)
                break
            _add_column(conn, table, name, _alter_def(defn))
        conn.commit()


def _ensure_schema(conn: sqlite3.Connection) -> None:
    """建表 + 老库迁移 + 索引 + user_version（幂等）。"""
    conn.executescript("\n".join(_TABLE_SQL))
    _migrate(conn)
    conn.executescript("\n".join(_INDEXES))
    try:
        row = conn.execute("PRAGMA user_version").fetchone()
        version = int(row[0]) if row else 0
    except sqlite3.OperationalError:
        version = 0
    if version < _SCHEMA_VERSION:
        # 只升不降：同一 db 文件可能还被其它模块使用
        conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
    conn.commit()


def init_db(db_path=None) -> None:
    """确保库/表存在且 schema 为最新（含老库列补齐迁移）。"""
    with _connect(db_path) as conn:
        _ensure_schema(conn)


def save_forecast(fc: dict, judgment: str = "",
                  created_at: Optional[str] = None,
                  db_path=None) -> int:
    """保存 5 周期预测（每周期一行，共享同一次生成），返回首行 id。"""
    created = created_at or fc.get("generated_at") or datetime.now().isoformat(
        timespec="seconds")
    created_dt = datetime.fromisoformat(created[:19])
    first_id = 0
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        for h, hd in fc.get("horizons", {}).items():
            mature = (created_dt
                      + timedelta(days=HORIZON_DAYS.get(h, 30))
                      ).isoformat(timespec="seconds")
            cur = conn.execute(
                "INSERT INTO forecasts(iid, horizon, as_of, created_at, "
                "mature_at, spot, currency, direction, prob_up, "
                "expected_ret_pct, p10_pct, p50_pct, p90_pct, factor_total, "
                "confidence, judgment, model_json) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fc.get("iid"), h, fc.get("as_of"), created, mature,
                 fc.get("spot"), fc.get("currency"), hd.get("direction"),
                 hd.get("prob_up"), hd.get("expected_ret_pct"),
                 hd.get("p10_pct"), hd.get("p50_pct"), hd.get("p90_pct"),
                 fc.get("factor_total"), fc.get("confidence"), judgment,
                 json.dumps(hd, ensure_ascii=False)))
            if not first_id:
                first_id = cur.lastrowid
        conn.commit()
    return first_id


def due_forecasts(now: Optional[datetime] = None,
                  iid: Optional[str] = None,
                  db_path=None) -> List[dict]:
    """已到期且未复盘的预测行。"""
    now = now or datetime.now()
    q = ("SELECT f.* FROM forecasts f LEFT JOIN outcomes o "
         "ON o.forecast_id = f.id WHERE o.forecast_id IS NULL "
         "AND f.mature_at <= ?")
    args = [now.isoformat(timespec="seconds")]
    if iid:
        q += " AND f.iid = ?"
        args.append(iid)
    q += " ORDER BY f.mature_at ASC LIMIT 200"
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        rows = conn.execute(q, args).fetchall()
    return [dict(r) for r in rows]


def resolve_forecast(forecast_id: int, realized_spot: float,
                     realized_date: str = "",
                     neutral_band_pct: Optional[float] = None,
                     db_path=None) -> Optional[dict]:
    """复盘一条预测：方向命中=1/失手=0（中性方向±band 内算命中）。

    命中判定统一走 `gold_advisor.hitrule.judge_hit`——存证、回测、
    校准三处共用同一口径。中性带按周期缩放（1w 0.5% ~ 1y 5%），
    固定 ±1% 会让长周期中性预测几乎必然判负。
    """
    from gold_advisor.hitrule import judge_hit
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        row = conn.execute("SELECT * FROM forecasts WHERE id=?",
                           (forecast_id,)).fetchone()
        if not row:
            return None
        realized_ret = (realized_spot / row["spot"] - 1.0) * 100.0 \
            if row["spot"] else 0.0
        d = row["direction"]
        hit = judge_hit(d, realized_ret,
                        predicted_ret_pct=row["expected_ret_pct"],
                        horizon=row["horizon"], band_pct=neutral_band_pct)
        hit = 0 if hit is None else int(hit)
        conn.execute(
            "INSERT OR REPLACE INTO outcomes(forecast_id, realized_spot, "
            "realized_date, realized_ret_pct, hit) VALUES(?,?,?,?,?)",
            (forecast_id, realized_spot,
             realized_date or datetime.now().date().isoformat(),
             round(realized_ret, 3), int(hit)))
        conn.commit()
        return {"forecast_id": forecast_id, "direction": d,
                "predicted_ret_pct": row["expected_ret_pct"],
                "realized_ret_pct": round(realized_ret, 3),
                "hit": int(hit)}


def hit_stats(iid: Optional[str] = None, horizon: Optional[str] = None,
              db_path=None) -> dict:
    """命中率统计（可按标的/周期过滤），含分周期明细。"""
    conds, args = [], []
    if iid:
        conds.append("f.iid = ?")
        args.append(iid)
    if horizon:
        conds.append("f.horizon = ?")
        args.append(horizon)
    where = ("AND " + " AND ".join(conds)) if conds else ""
    base = ("FROM forecasts f JOIN outcomes o ON o.forecast_id=f.id "
            "WHERE 1=1 " + where)
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        row = conn.execute(
            f"SELECT COUNT(*) n, SUM(o.hit) hits, "
            f"AVG(o.realized_ret_pct) avg_real, "
            f"AVG(f.expected_ret_pct) avg_pred {base}", args).fetchone()
        by_h = conn.execute(
            f"SELECT f.horizon, COUNT(*) n, SUM(o.hit) hits {base} "
            f"GROUP BY f.horizon", args).fetchall()
    n = row["n"] or 0
    hits = row["hits"] or 0
    return {
        "n": n, "hits": hits,
        "hit_rate": round(hits / n, 3) if n else None,
        "avg_predicted_ret_pct": round(row["avg_pred"], 2) if row["avg_pred"] is not None else None,
        "avg_realized_ret_pct": round(row["avg_real"], 2) if row["avg_real"] is not None else None,
        "by_horizon": {r["horizon"]: {"n": r["n"],
                                      "hit_rate": round(r["hits"] / r["n"], 3)
                                      if r["n"] else None}
                       for r in by_h},
    }


def recent_forecasts(limit: int = 20, iid: Optional[str] = None,
                     db_path=None) -> List[dict]:
    """最近预测（新→旧），供 CLI/报告展示。"""
    q = "SELECT * FROM forecasts"
    args: list = []
    if iid:
        q += " WHERE iid=?"
        args.append(iid)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        rows = conn.execute(q, args).fetchall()
    return [dict(r) for r in rows]


# ── 回测结果落库（v1.1.0） ──

def save_backtest_rows(rows: List[dict], db_path=None) -> int:
    """保存回测矩阵行（[{iid,horizon,model,n,hits,hit_rate,mae_pct}]）。"""
    now = datetime.now().isoformat(timespec="seconds")
    payload = [(now, str(r.get("iid", "")), str(r.get("horizon", "")),
                str(r.get("model", "")), int(r.get("n") or 0),
                int(r.get("hits") or 0),
                float(r["hit_rate"]) if r.get("hit_rate") is not None else None,
                float(r["mae_pct"]) if r.get("mae_pct") is not None else None)
               for r in rows if r.get("n")]
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        if not payload:
            return 0
        conn.executemany(
            "INSERT INTO backtest_stats(created_at, iid, horizon, model, "
            "n, hits, hit_rate, mae_pct) VALUES(?,?,?,?,?,?,?,?)", payload)
        conn.commit()
    return len(payload)


def recent_backtests(limit: int = 50, iid: Optional[str] = None,
                     db_path=None) -> List[dict]:
    """最近回测结果（新→旧）。"""
    q = "SELECT * FROM backtest_stats"
    args: list = []
    if iid:
        q += " WHERE iid=?"
        args.append(iid)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        rows = conn.execute(q, args).fetchall()
    return [dict(r) for r in rows]


def tracked_iids(db_path=None) -> List[str]:
    """已有复盘结果的标的列表（跟进分析用）。"""
    with _connect(db_path) as conn:
        _ensure_schema(conn)
        rows = conn.execute(
            "SELECT DISTINCT f.iid FROM forecasts f "
            "JOIN outcomes o ON o.forecast_id=f.id "
            "ORDER BY f.iid").fetchall()
    return [r["iid"] for r in rows]
