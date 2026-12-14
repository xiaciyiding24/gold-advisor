#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库同步状态机（kb_sync.py）

目标注册表 + 幂等状态 + 失败隔离:
  add_target / remove_target / list_targets
  build_bundle(payload, what) → 标准载荷
  run_sync(bundle, targets=None) → (成功名单, 失败名单, 明细)
状态: <state_dir>/kb_state.json（GOLD_ADVISOR_STATE_DIR 可隔离）
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from gold_advisor.config import resolve_state_dir
from gold_advisor.models_horizons import ORDER
from gold_advisor import kb_adapters
from gold_advisor import kb_render

STATE_FILE = "kb_state.json"


def _state_path() -> Path:
    return resolve_state_dir() / STATE_FILE


def _empty_state() -> dict:
    return {"targets": {}, "sync_state": {}}


def _warn(msg: str) -> None:
    """告警走 stderr（stdout 是报告输出通道）。"""
    sys.stderr.write(f"[gold-advisor][kb_sync] {msg}\n")


def _quarantine(p: Path) -> Optional[Path]:
    """损坏的状态文件改名保留（不删）——避免静默丢数据。"""
    try:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        dst = p.with_name(f"{p.stem}.corrupt-{ts}{p.suffix}")
        n = 1
        while dst.exists():
            dst = p.with_name(f"{p.stem}.corrupt-{ts}-{n}{p.suffix}")
            n += 1
        os.replace(str(p), str(dst))
        return dst
    except OSError:
        return None


def _corrupt_state(p: Path, reason: str) -> dict:
    """损坏状态的可观测出口：保留原文件 + "_error" 信号 + stderr 告警。"""
    kept = _quarantine(p)
    state = _empty_state()
    if kept is not None:
        state["_error"] = (f"{reason}：{p}；原文件已保留为 {kept.name}；"
                           "幂等记录已丢失，请重新登记目标")
    else:
        state["_error"] = (f"{reason}：{p}；原文件保留失败（请手动备份）；"
                           "幂等记录已丢失，请重新登记目标")
    _warn(state["_error"])
    return state


def load_state() -> dict:
    """读取同步状态（目标注册表 + 幂等记录）。

    解析失败不再静默返回空状态——那会让全部已登记目标连同幂等 hash 一起
    消失且毫无告警，下次同步全部走「新建」分支（ima 重复建笔记、
    markdown 重复落文件）。现在：原文件改名保留为
    <name>.corrupt-<时间戳>.json，返回值带 "_error" 信号（并写 stderr
    告警），上层据此提示用户「状态文件损坏，幂等记录已丢失，
    请重新登记目标」。
    """
    p = _state_path()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty_state()
    except OSError as e:
        state = _empty_state()
        state["_error"] = f"状态文件不可读（{p}）：{e}；请检查目录权限"
        _warn(state["_error"])
        return state
    try:
        data = json.loads(raw)
    except ValueError as e:
        return _corrupt_state(p, f"状态文件不是合法 JSON（{e}）")
    if not isinstance(data, dict):
        return _corrupt_state(p, "状态文件结构非法（顶层不是对象）")
    return data


def save_state(state: dict) -> None:
    """原子写状态：同目录临时文件 + os.replace（Windows 原子替换安全）。

    避免写到一半崩溃留下半截 JSON（原实现直接 write_text，崩溃即损坏）。
    """
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: v for k, v in (state or {}).items() if k != "_error"}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    tmp = p.with_name(f"{p.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(str(tmp), str(p))
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def add_target(name: str, type_: str, path: str = "",
               options: Optional[dict] = None) -> dict:
    if type_ not in kb_adapters.TARGET_TYPES:
        raise ValueError(f"未知类型: {type_}（可选 "
                         f"{kb_adapters.TARGET_TYPES}）")
    state = load_state()
    tgt = {"name": name, "type": type_}
    if path:
        tgt["path"] = path
    if options:
        tgt["options"] = options
    state.setdefault("targets", {})[name] = tgt
    save_state(state)
    return tgt


def remove_target(name: str) -> bool:
    state = load_state()
    removed = state.get("targets", {}).pop(name, None) is not None
    state.get("sync_state", {}).pop(name, None)
    if removed:
        save_state(state)
    return removed


def list_targets() -> List[dict]:
    state = load_state()
    out = []
    for t in (state.get("targets") or {}).values():
        row = dict(t)
        row["net"] = t.get("type") in kb_adapters.NET_TYPES
        out.append(row)
    return out


def get_target(name: str) -> Optional[dict]:
    return (load_state().get("targets") or {}).get(name)


def _content_hash(bundle: dict) -> str:
    """内容指纹：剔除运行时字段（generated_at/store_id 等）——
    幂等判断的是「分析内容」是否变化，生成时间戳不属于内容
    （否则同一数据同秒后才判等，跨秒即误判为变化）。"""
    fc = bundle.get("forecast")
    if isinstance(fc, dict):
        fc = {k: v for k, v in fc.items()
              if k not in ("generated_at", "store_id", "store_error")}
    raw = json.dumps({"m": bundle.get("markdown", ""), "f": fc},
                     ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def build_bundle(fc: dict, what: Optional[List[str]] = None) -> dict:
    """预测结果 → 标准同步载荷。

    what: forecast（主摘要+机器行）/ factors / summary（同 forecast 主体）
    """
    what = what or ["forecast", "factors", "summary"]
    iid = fc.get("iid", "?")
    as_of = fc.get("as_of", "")
    parts = []
    if "summary" in what or "forecast" in what:
        parts.append(kb_render.summary_markdown(fc))
    if "factors" in what:
        parts.append("## 因子原始载荷\n```\n"
                     + kb_render.factors_text(fc) + "\n```")
    body = "\n\n".join(parts)
    bundle = {
        "bundle_key": f"{iid}_{as_of}",
        "title": f"黄金分析 {iid} {as_of}",
        "markdown": body,
        "forecast": fc,
        "machine": kb_render.machine_line(fc),
        "direction": next(
            (((fc.get("horizons") or {}).get(h) or {}).get("direction")
             for h in ("1y",) if h in (fc.get("horizons") or {})),
            (fc.get("horizons") or {}).get("1m", {}).get("direction",
                                                         "neutral")),
        "tags": "#黄金 #gold-advisor",
        "what": what,
    }
    bundle["content_hash"] = _content_hash(bundle)
    return bundle


def run_sync(bundle: dict, target_names: Optional[List[str]] = None,
             force: bool = False) -> Tuple[List[str], List[str], List[dict]]:
    """同步到目标（缺省=全部已登记目标）。返回 (成功, 失败, 明细)。

    幂等三态：
      - 内容 hash 未变 → 跳过（success, action=skipped）
      - hash 变了 → ima 走追加更新段；其余类型直接覆盖写（幂等键写）
      - 无记录 → 新建
    """
    state = load_state()  # 损坏时 load_state 已告警并给出 "_error" 信号
    targets = state.get("targets") or {}
    names = target_names or list(targets)
    ok_list: List[str] = []
    fail_list: List[str] = []
    details: List[dict] = []
    sync_state = state.setdefault("sync_state", {})
    for name in names:
        tgt = targets.get(name)
        if not tgt:
            fail_list.append(name)
            details.append({"target": name, "error": "目标未登记"})
            continue
        ttype = tgt.get("type", "")
        prev = (sync_state.get(name) or {}).get(bundle.get("bundle_key"))
        rec = dict(prev or {})
        try:
            if not force and prev and prev.get("hash") == bundle.get(
                    "content_hash"):
                ok_list.append(name)
                details.append({"target": name, "action": "skipped",
                                "reason": "内容未变"})
                continue
            if ttype == "ima":
                mode = "append" if prev and prev.get("remote_id") \
                    else "create"
                work = dict(bundle, ima_mode=mode,
                            append_text=f"更新时间 "
                                        f"{datetime.now().isoformat(timespec='seconds')}"
                                        f"；方向 {bundle.get('direction')}")
                remote = kb_adapters.sync_target(tgt, work)
            else:
                remote = kb_adapters.sync_target(tgt, bundle)
            rec.update({"hash": bundle.get("content_hash"),
                        "remote_id": remote or prev.get("remote_id", "")
                        if prev else remote or "",
                        "updated_at": datetime.now().isoformat(
                            timespec="seconds")})
            sync_state.setdefault(name, {})[bundle["bundle_key"]] = rec
            ok_list.append(name)
            details.append({"target": name, "action":
                            "append" if ttype == "ima" and prev else "write",
                            "remote": remote})
        except Exception as e:  # noqa: BLE001 失败隔离
            fail_list.append(name)
            details.append({"target": name, "error": str(e)[:200]})
            continue
        # 状态落盘与远端写入解耦：远端已写成功即记成功，
        # 落盘失败只单独告警（否则下次会把已写成功当失败 → 重复写入）。
        try:
            save_state(state)
        except Exception as e:  # noqa: BLE001
            msg = (f"状态落盘失败（{name}）：{e}；远端已写入成功，"
                   "但幂等记录未保存，下次同步可能重复写入")
            _warn(msg)
            details.append({"target": name, "warning": msg})
    return ok_list, fail_list, details
