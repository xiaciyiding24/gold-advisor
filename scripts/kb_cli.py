#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库 CLI（kb_cli.py）

用法:
  python scripts/kb_cli.py add-target ob --type obsidian --path D:\\ObsidianVault\\黄金
  python scripts/kb_cli.py add-target ima1 --type ima --options lib=xxx
  python scripts/kb_cli.py add-target dify1 --type dify --options dataset=xxx
  python scripts/kb_cli.py list-targets
  python scripts/kb_cli.py write --iid GC --what forecast,factors,summary
  python scripts/kb_cli.py write --target ob,ima1 --iid GC
  python scripts/kb_cli.py read --iid GC --target ob
  python scripts/kb_cli.py search "实际利率" --target ob
  python scripts/kb_cli.py compare --iid GC --target ob
  python scripts/kb_cli.py remove-target ob
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 不写 .pyc：本 skill 包会被上传/分发，__pycache__ 里的 .pyc 会被上传
# 系统判为"不支持的文件类型"直接拒收。必须在 import gold_advisor 之前设置。
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from gold_advisor import VERSION  # noqa: E402
from gold_advisor import kb_reader
from gold_advisor import kb_sync # noqa: E402
from gold_advisor import models_ensemble as ensemble # noqa: E402


def _fc_for(iid: str) -> dict:
    """取当前预测（离线自动降级 sample，可跑）。"""
    return ensemble.run_forecast(iid, mc_paths=200)


# options 里承载凭证的键（kb_adapters 取 opts.get("token")/opts.get("api_key")）
_SECRET_OPTION_HINTS = ("token", "key", "secret", "password", "passwd",
                         "credential", "auth", "bearer")


def _redact_options(options) -> dict:
    """options 键级脱敏：命中凭证关键字的值替换为 ***REDACTED***。

    list-targets 之类的展示路径不得明文打印 token/api_key。
    """
    if not isinstance(options, dict):
        return {}
    out = {}
    for k, v in options.items():
        if any(h in str(k).lower() for h in _SECRET_OPTION_HINTS):
            out[k] = "***REDACTED***"
        else:
            out[k] = v
    return out


def cmd_add_target(a):
    opts = {}
    for kv in (a.options or "").split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            opts[k.strip()] = v.strip()
    t = kb_sync.add_target(a.name, a.type, path=a.path or "", options=opts)
    print(f"已登记目标: {a.name} ({t['type']})")


def cmd_list(a):
    targets = kb_sync.list_targets()
    if not targets:
        print("暂无目标，先 add-target")
        return
    for t in targets:
        mark = "NET" if t.get("net") else "local"
        parts = []
        if t.get("path"):
            parts.append(str(t["path"]))
        opts = _redact_options(t.get("options"))
        if opts:
            parts.append(", ".join(f"{k}={v}" for k, v in opts.items()))
        print(f"{t['name']:12s} {t['type']:10s} [{mark}] "
              f"{' '.join(parts) or '—'}")


def cmd_remove(a):
    print("已移除" if kb_sync.remove_target(a.name) else "目标不存在")


def cmd_write(a):
    what = [x.strip() for x in (a.what or "").split(",") if x.strip()]
    targets = [x.strip() for x in (a.target or "").split(",")
               if x.strip()] or None
    for iid in [x.strip().upper() for x in a.iid.split(",") if x.strip()]:
        try:
            fc = _fc_for(iid)
        except KeyError as e:
            print(f"{iid}: {e.args[0]}")
            continue
        bundle = kb_sync.build_bundle(fc, what=what or None)
        ok, fail, details = kb_sync.run_sync(bundle, target_names=targets,
                                             force=a.force)
        print(f"{iid}: 成功 {ok or '—'} ｜ 失败 {fail or '—'}")
        for d in details:
            if d.get("error"):
                print(f"    ! {d['target']}: {d['error']}")
            elif d.get("action") == "skipped":
                print(f"    = {d['target']}: 内容未变，跳过")


def cmd_read(a):
    hist = kb_reader.read_history(a.iid.upper(), a.target, limit=a.limit)
    if not hist:
        print(f"{a.target} 中无 {a.iid} 的预测记录")
        return
    for h in hist:
        f = h.get("forecast") or {}
        print(f"{f.get('as_of')} 信号 {f.get('signal')} 现价 "
              f"{f.get('spot')} ｜ {h.get('file', '')}")


def cmd_search(a):
    tgt = kb_sync.get_target(a.target)
    ttype = (tgt or {}).get("type")
    if ttype in ("markdown", "obsidian"):
        hits = kb_reader.search_markdown(a.query, a.target)
    elif ttype == "dify":
        hits = kb_reader.dify_retrieve(a.query, a.target)
    elif ttype == "ima":
        hits = kb_reader.ima_search(a.query, a.target)
    else:
        print(f"目标类型 {ttype} 不支持检索")
        return
    for h in hits[:a.limit]:
        print(f"- {h.get('title') or h.get('file', '')}: "
              f"{(h.get('snippet') or h.get('content', ''))[:80]}")


def cmd_compare(a):
    from gold_advisor import models_ensemble as ens
    fc = ens.run_forecast(a.iid.upper(), mc_paths=200)
    out = kb_reader.compare_with_history(fc, a.target)
    print(json.dumps(out, ensure_ascii=False, indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="kb_cli", description=f"gold-advisor v{VERSION} 知识库同步")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("add-target")
    sp.add_argument("name")
    sp.add_argument("--type", dest="type", required=True)
    sp.add_argument("--path", default="")
    sp.add_argument("--options", default="")
    sp.set_defaults(fn=cmd_add_target)

    sp = sub.add_parser("list-targets")
    sp.set_defaults(fn=cmd_list)

    sp = sub.add_parser("remove-target")
    sp.add_argument("name")
    sp.set_defaults(fn=cmd_remove)

    sp = sub.add_parser("write")
    sp.add_argument("--iid", default="GC")
    sp.add_argument("--what", default="forecast,factors,summary")
    sp.add_argument("--target", default="")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(fn=cmd_write)

    sp = sub.add_parser("read")
    sp.add_argument("--iid", required=True)
    sp.add_argument("--target", required=True)
    sp.add_argument("--limit", type=int, default=10)
    sp.set_defaults(fn=cmd_read)

    sp = sub.add_parser("search")
    sp.add_argument("--target", required=True)
    sp.add_argument("query")
    sp.add_argument("--limit", type=int, default=10)
    sp.set_defaults(fn=cmd_search)

    sp = sub.add_parser("compare")
    sp.add_argument("--iid", required=True)
    sp.add_argument("--target", required=True)
    sp.set_defaults(fn=cmd_compare)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
