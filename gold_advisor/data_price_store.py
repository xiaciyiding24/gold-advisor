#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日价格累积库（data_price_store.py）

SQLite daily_prices 表按 (iid, date) 主键累积每日行情（与预测存证
同库 gold_history.db）。作用：
  1. 每日例行任务把拉到的行情落库，历史随时间自动增长；
  2. 回测可取到远超单次拉取窗口的长历史；
  3. merge_with_live 提供「本地库 × 最新行情」合并去重（live 优先）。
幂等：同 (iid, date) 重复写入 INSERT OR REPLACE，live 值覆盖旧值。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from gold_advisor.config import resolve_db_path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_prices (
    iid TEXT NOT NULL,
    date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, vol REAL,
    source TEXT,
    fetched_at TEXT,
    PRIMARY KEY (iid, date)
);
CREATE INDEX IF NOT EXISTS idx_dp_iid ON daily_prices(iid);
"""


def _connect(db_path=None) -> sqlite3.Connection:
    p = Path(db_path) if db_path is not None else resolve_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=None) -> None:
    with _connect(db_path) as conn:
        conn.executescript(_SCHEMA)


def upsert_rows(iid: str, rows: List[dict], source: str = "",
                db_path=None) -> int:
    """写入行情行（[{date,open,high,low,close,vol}]），返回写入行数。"""
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    payload = []
    for r in rows or []:
        d = str(r.get("date", ""))[:10]
        if not d or not r.get("close"):
            continue
        payload.append((iid, d, float(r.get("open") or 0.0),
                        float(r.get("high") or 0.0),
                        float(r.get("low") or 0.0),
                        float(r["close"]),
                        float(r.get("vol") or 0.0),
                        source or str(r.get("source", "")), now))
    if not payload:
        return 0
    with _connect(db_path) as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO daily_prices(iid, date, open, high, "
            "low, close, vol, source, fetched_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)", payload)
    return len(payload)


def get_history(iid: str, limit: Optional[int] = None,
                db_path=None) -> List[dict]:
    """读本地库行情（日期升序）。"""
    init_db(db_path)
    q = "SELECT date, open, high, low, close, vol, source " \
        "FROM daily_prices WHERE iid=? ORDER BY date"
    args: list = [iid]
    if limit:
        q += " DESC LIMIT ?"
        args.append(int(limit))
        rows = [dict(r) for r in _connect(db_path).execute(q, args)]
        return list(reversed(rows))
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args)]


def last_date(iid: str, db_path=None) -> Optional[str]:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT MAX(date) d FROM daily_prices WHERE "
                           "iid=?", (iid,)).fetchone()
    return row["d"] if row and row["d"] else None


def coverage(db_path=None) -> List[dict]:
    """各标的本地库覆盖情况（行数/首末日期）。"""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT iid, COUNT(*) n, MIN(date) first, MAX(date) last "
            "FROM daily_prices GROUP BY iid ORDER BY iid").fetchall()
    return [dict(r) for r in rows]


def _has_full_ohlc(r: dict) -> bool:
    """live 行是否带完整 OHLC（用于防止覆盖本地完整历史）。"""
    return bool(r.get("open")) and bool(r.get("high")) and bool(r.get("low"))


def merge_with_live(iid: str, live_rows: Optional[List[dict]] = None,
                    days: int = 400, refresh: bool = True,
                    db_path=None) -> dict:
    """合并本地库与最新行情并落库（live 优先，按日期去重）。

    live_rows 缺省时自动拉取（fetch_history，离线自动降级 sample）。
    保护：对本地已存在的日期，若 live 行缺完整 OHLC（如仅 close 的行情），
    跳过该行，避免 INSERT OR REPLACE 把已有 open/high/low 归零破坏历史。
    Returns: {iid, total, new, last, source}
    """
    source = ""
    if live_rows is None:
        from gold_advisor.data_prices import fetch_history
        r = fetch_history(iid, days=days, refresh=refresh)
        live_rows = r.get("rows") or []
        source = r.get("source", "")
    store_rows = get_history(iid, db_path=db_path)
    have = {r["date"] for r in store_rows}
    new_dates = [str(r.get("date", ""))[:10] for r in live_rows
                 if str(r.get("date", ""))[:10] not in have]
    safe_live = [r for r in live_rows
                 if str(r.get("date", ""))[:10] not in have
                 or _has_full_ohlc(r)]
    n = upsert_rows(iid, safe_live, source=source, db_path=db_path)
    merged = get_history(iid, db_path=db_path)
    return {"iid": iid, "total": len(merged), "new": len(new_dates),
            "written": n, "last": merged[-1]["date"] if merged else None,
            "source": source}
