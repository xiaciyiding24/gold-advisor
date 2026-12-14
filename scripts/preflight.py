#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行环境探测（preflight.py）

在跑任何分析命令**之前**先确认环境可用，输出可直接执行的命令前缀。

为什么必须有这个脚本：`python` 命令在很多 Windows 机器上指向
LibreOffice / Anaconda / Store 版 Python，**不含项目依赖**，
直接 `python scripts/gold_cli.py analyze` 会以
`ModuleNotFoundError: No module named 'pandas'` 崩掉——
而错误信息完全指不到真正的原因。

用法:
  python scripts/preflight.py            # 人类可读报告
  python scripts/preflight.py --json     # 机器可读（供 agent 解析）
  python scripts/preflight.py --check    # 只查退出码（0=可用）

退出码: 0=环境可用 / 1=不可用（缺依赖或无任何数据源）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# 不写 .pyc：本 skill 包会被上传/分发，__pycache__ 里的 .pyc 会被上传
# 系统判为"不支持的文件类型"直接拒收。必须在 import gold_advisor 之前设置。
sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parent.parent

#: 运行必需依赖（缺任一 → 不可用）
REQUIRED = ["pandas", "numpy", "statsmodels", "arch", "matplotlib", "yaml"]
#: 可选依赖（缺 → 对应能力不可用，但不影响主流程）
OPTIONAL = {
    "yfinance": "yfinance 标的（XAU/GLD/GDX）实时行情",
    "akshare": "上金所 Au9999 历史（ak_sge 后端）",
    "docx": "Word 报告",
    "pptx": "PPT 报告",
    "reportlab": "PDF 报告",
    "mcp": "MCP Server（14 工具）",
    "pytest": "离线测试",
}


def _ver(mod: str):
    """取已安装版本（不真正 import，避免重依赖拖慢探测）。"""
    try:
        import importlib.metadata as md
        return md.version(mod)
    except Exception:  # noqa: BLE001
        return None


def _dist_name(mod: str) -> str:
    return {"yaml": "PyYAML", "docx": "python-docx", "pptx": "python-pptx",
            "arch": "arch"}.get(mod, mod)


def _has(mod: str) -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def _missing_in_process() -> list:
    """就地检查当前解释器缺哪些依赖（无需子进程，最可靠）。"""
    return [m for m in REQUIRED if not _has(m)]


def _clean_env() -> dict:
    """净化子进程环境。

    LibreOffice 自带的 Python 会设 PYTHONHOME/PYTHONPATH 指向自己的
    python-core，子进程 Python 继承后会直接启动失败（rc=1、无输出）。
    探测其它解释器时必须剥掉这些变量。
    """
    env = dict(os.environ)
    for k in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP",
              "PYTHONEXECUTABLE", "PYTHONUSERBASE"):
        env.pop(k, None)
    return env


# ── 解释器探测 ──────────────────────────────────────────────

def _candidate_interpreters():
    """列出候选 Python 解释器（当前进程 + py 启动器 + 常见安装位置）。"""
    import re
    out = []

    def add(path, label):
        try:
            p = Path(path)
        except (TypeError, ValueError):
            return
        if not p.exists():
            return
        s = str(p)
        if s not in [x["exe"] for x in out]:
            out.append({"exe": s, "label": label})

    add(sys.executable, "当前解释器")
    # py 启动器（Windows 官方安装）
    try:
        r = subprocess.run(["py", "-0p"], capture_output=True, text=True,
                           timeout=20, env=_clean_env())
        for line in (r.stdout or "").splitlines():
            m = re.search(r"[A-Za-z]:\\[^\r\n]*?python\.exe", line)
            if not m:
                continue
            ver = ""
            vm = re.search(r"-V:([\d.]+)", line)
            if vm:
                ver = vm.group(1)
            add(m.group(0), f"py 启动器 {ver}".strip())
    except Exception:  # noqa: BLE001
        pass
    # 常见安装位置
    homes = []
    for h in (Path.home(), Path(os.environ.get("LOCALAPPDATA", "")) if
              os.environ.get("LOCALAPPDATA") else None):
        if h and h not in homes:
            homes.append(h)
    for home in homes:
        base = home / "AppData/Local/Programs/Python"
        if base.is_dir():
            for d in sorted(base.glob("Python3*"), reverse=True):
                add(d / "python.exe", f"{d.name} 安装目录")
    for p in ("C:/Python311", "C:/Python312", "C:/Python313",
              "C:/Program Files/Python311", "C:/Program Files/Python312"):
        try:
            add(Path(p) / "python.exe", f"{p} 安装目录")
        except (TypeError, ValueError):
            pass
    return out


def _probe_interpreter(exe: str):
    """在给定解释器里检查依赖是否齐全（用 -c 避免污染当前进程）。"""
    code = (
        "import importlib.util,json,sys;"
        "mods=%r;"
        "missing=[m for m in mods if importlib.util.find_spec(m) is None];"
        "print(json.dumps({'ver':'.'.join(map(str,sys.version_info[:3])),"
        "'missing':missing}))" % (REQUIRED,)
    )
    try:
        r = subprocess.run([exe, "-c", code], capture_output=True,
                           text=True, timeout=60, env=_clean_env())
        if r.returncode != 0:
            return None
        out = (r.stdout or "").strip().splitlines()
        return json.loads(out[-1]) if out else None
    except Exception:  # noqa: BLE001
        return None


def check_python() -> dict:
    """解释器体检：当前解释器是否可用 + 推荐哪个。"""
    # 当前解释器：就地检测（不依赖子进程，最可靠）
    missing = _missing_in_process()
    ver = ".".join(str(x) for x in sys.version_info[:3])
    current = {"exe": sys.executable, "version": ver, "missing": missing,
               "ok": not missing}
    cands = []
    for c in _candidate_interpreters():
        if c["exe"] == sys.executable:
            continue
        info = _probe_interpreter(c["exe"])
        if not info:
            continue
        cands.append({
            "exe": c["exe"], "label": c["label"], "version": info["ver"],
            "missing": info["missing"], "ok": not info["missing"],
        })
    usable = [c for c in cands if c["ok"]]
    # 优先版本号高（依赖齐全）的候选
    usable.sort(key=lambda c: tuple(-int(x) for x in c["version"].split(".")
                                       if x.isdigit()) or (0,))
    return {
        "current": current,
        "candidates": cands,
        "recommended": usable[0]["exe"] if usable else None,
    }


# ── 依赖体检 ────────────────────────────────────────────────

def check_deps() -> dict:
    req = {m: _ver(_dist_name(m)) for m in REQUIRED}
    opt = {m: _ver(_dist_name(m)) for m in OPTIONAL}
    return {
        "required": {k: {"installed": v is not None, "version": v}
                     for k, v in req.items()},
        "optional": {k: {"installed": v is not None, "version": v,
                         "purpose": OPTIONAL[k]} for k, v in opt.items()},
    }


# ── 数据源体检 ──────────────────────────────────────────────

def _probe_url(name: str, url: str, headers=None, timeout: int = 10) -> dict:
    try:
        import urllib.request
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(400)
        return {"name": name, "ok": True, "detail": f"HTTP {r.status}"}
    except Exception as e:  # noqa: BLE001
        return {"name": name, "ok": False, "detail": f"{type(e).__name__}: {str(e)[:70]}"}


def check_sources() -> dict:
    """探测各数据源当前可用性（东财/新浪/腾讯/yfinance）。"""
    out = []
    if os.environ.get("GOLD_ADVISOR_OFFLINE") == "1":
        return [{"name": "全部数据源", "ok": False,
                 "detail": "GOLD_ADVISOR_OFFLINE=1（离线模式，跳过探测）"}]

    # 东财 push2（用 skill 自带客户端，才能带上正确的 UA/SSL 上下文）
    try:
        sys.path.insert(0, str(SKILL_DIR))
        from gold_advisor import data_em_push2 as em
        rows = em.fetch_em_klines("101.GC00Y", days=5)
        out.append({"name": "东财 push2（COMEX金/沪金/ETF/指数）",
                    "ok": bool(rows),
                    "detail": f"{len(rows)} 根K线" if rows else "无数据（限流/封IP）"})
    except Exception as e:  # noqa: BLE001
        out.append({"name": "东财 push2", "ok": False,
                    "detail": f"{type(e).__name__}: {str(e)[:60]}"})

    # 新浪/腾讯（实时报价）
    try:
        from gold_advisor import data_sina_client as sc
        q = sc.fetch_sina_quote("hf_XAU")
        out.append({"name": "新浪 hq（伦敦金实时报价）", "ok": bool(q),
                    "detail": (f"{q.get('price')} {q.get('date')}") if q
                    else "无数据"})
    except Exception as e:  # noqa: BLE001
        out.append({"name": "新浪 hq", "ok": False,
                    "detail": f"{type(e).__name__}: {str(e)[:60]}"})

    # yfinance
    try:
        import yfinance as yf
        h = yf.Ticker("XAUUSD=X").history(period="5d")
        out.append({"name": "yfinance（XAU/GLD/GDX）", "ok": bool(len(h)),
                    "detail": f"{len(h)} 根K线" if len(h) else "无数据（限流）"})
    except Exception as e:  # noqa: BLE001
        out.append({"name": "yfinance", "ok": False,
                    "detail": f"{type(e).__name__}: {str(e)[:60]}"})

    # 上金所（akshare）
    try:
        from gold_advisor import data_ak_client as ak
        rows = ak.fetch_sge_history(days=30)
        out.append({"name": "上金所 Au9999（akshare）", "ok": bool(rows),
                    "detail": f"{len(rows)} 根K线" if rows else "无数据"})
    except Exception as e:  # noqa: BLE001
        out.append({"name": "上金所 Au9999", "ok": False,
                    "detail": f"{type(e).__name__}: {str(e)[:60]}"})
    return out


def check_local_store() -> dict:
    """本地价格库覆盖（网络全挂时的最后防线，也是回测样本来源）。"""
    try:
        sys.path.insert(0, str(SKILL_DIR))
        from gold_advisor import data_price_store as ps
        cov = ps.coverage()
        total = sum(c["n"] for c in cov)
        last = max((c["last"] or "" for c in cov), default="")
        return {"instruments": len(cov), "rows": total, "latest": last,
                "coverage": cov}
    except Exception as e:  # noqa: BLE001
        return {"instruments": 0, "rows": 0, "latest": "", "error": str(e)}


# ── 路径与字体 ──────────────────────────────────────────────

def check_paths() -> dict:
    out = {}
    try:
        sys.path.insert(0, str(SKILL_DIR))
        from gold_advisor import config
        od = config.resolve_output_dir()
        out["output_dir"] = str(od)
        try:
            od.mkdir(parents=True, exist_ok=True)
            probe = od / ".preflight_write_test"
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
            out["output_writable"] = True
        except OSError as e:
            out["output_writable"] = False
            out["output_error"] = str(e)[:80]
        db = config.resolve_db_path()
        out["db_path"] = str(db)
        try:
            db.parent.mkdir(parents=True, exist_ok=True)
            out["db_writable"] = True
        except OSError as e:
            out["db_writable"] = False
            out["db_error"] = str(e)[:80]
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:120]
    # 中文字体
    try:
        from gold_advisor import reports_fonts as rf
        f = rf.find_cn_font_file()
        out["cn_font"] = str(f) if f else None
        out["cn_font_ok"] = bool(f)
    except Exception as e:  # noqa: BLE001
        out["cn_font_ok"] = False
        out["cn_font_error"] = str(e)[:100]
    return out


# ── 主流程 ──────────────────────────────────────────────────

def run_probe() -> dict:
    py = check_python()
    deps = check_deps()
    srcs = check_sources()
    store = check_local_store()
    paths = check_paths()
    ready = py["current"]["ok"]
    any_source = any(s["ok"] for s in srcs)
    verdict = "ready"
    notes = []
    if not ready:
        verdict = "not_ready"
        notes.append("当前解释器缺依赖，改用推荐解释器或补装依赖")
        if py["recommended"]:
            notes.append(f"推荐：\"{py['recommended']}\"")
    if not any_source:
        verdict = "not_ready"
        notes.append("所有在线数据源均不可用（离线模式或网络被封）")
        if store["rows"]:
            notes.append(f"可退回本地价格库（{store['rows']} 行，最新 {store['latest']}）")
        else:
            notes.append("本地价格库为空，将退化为内置样例假数据——结论不可用于投资决策")
    return {"ok": verdict == "ready", "verdict": verdict, "notes": notes,
            "python": py, "deps": deps, "sources": srcs,
            "local_store": store, "paths": paths,
            "skill_version": _skill_version()}


def _skill_version() -> str:
    try:
        sys.path.insert(0, str(SKILL_DIR))
        from gold_advisor import VERSION
        return VERSION
    except Exception:  # noqa: BLE001
        return "unknown"


def cmd_prefix(py_info: dict) -> str:
    """生成可直接粘贴执行的命令前缀。"""
    if py_info["current"]["ok"]:
        return "python"
    if py_info["recommended"]:
        return f'& "{py_info["recommended"]}"'
    return "python"


def render(r: dict) -> str:
    L = []
    py = r["python"]
    L.append(f"◆ gold-advisor v{r['skill_version']} 运行环境探测")
    L.append("")
    L.append("◆ Python 解释器")
    c = py["current"]
    mark = "✓" if c["ok"] else "✗"
    L.append(f"  {mark} 当前: Python {c['version']}  {c['exe']}")
    if not c["ok"]:
        L.append(f"      缺少依赖: {', '.join(c['missing'])}")
    for cand in py["candidates"]:
        if cand["exe"] == c["exe"]:
            continue
        m2 = "✓" if cand["ok"] else "✗"
        extra = "" if cand["ok"] else f"  缺少: {', '.join(cand['missing'])}"
        L.append(f"  {m2} 候选: Python {cand['version']}  {cand['exe']}{extra}")
    if py["recommended"]:
        L.append(f"  → 建议前缀: {cmd_prefix(py)}")

    L.append("")
    L.append("◆ 依赖包")
    for k, v in r["deps"]["required"].items():
        L.append(f"  {'✓' if v['installed'] else '✗'} {k:12s} "
                 f"{v['version'] or '未安装'}")
    miss_opt = [k for k, v in r["deps"]["optional"].items() if not v["installed"]]
    if miss_opt:
        L.append("  可选缺失: " + ", ".join(
            f"{k}({r['deps']['optional'][k]['purpose']})" for k in miss_opt))
    else:
        L.append("  ✓ 全部可选依赖已安装")

    L.append("")
    L.append("◆ 数据源")
    for s in r["sources"]:
        L.append(f"  {'✓' if s['ok'] else '✗'} {s['name']:38s} {s['detail']}")

    st = r["local_store"]
    L.append("")
    L.append("◆ 本地价格库（网络全挂时的兜底 / 回测样本源）")
    if st.get("error"):
        L.append(f"  ✗ {st['error']}")
    else:
        L.append(f"  {'✓' if st['rows'] else '✗'} {st['instruments']} 个标的 / "
                 f"{st['rows']} 行，最新 {st['latest'] or '无'}")

    p = r["paths"]
    L.append("")
    L.append("◆ 路径与字体")
    L.append(f"  {'✓' if p.get('output_writable') else '✗'} 输出目录 {p.get('output_dir')}")
    L.append(f"  {'✓' if p.get('db_writable') else '✗'} 数据库   {p.get('db_path')}")
    L.append(f"  {'✓' if p.get('cn_font_ok') else '✗'} 中文字体 {p.get('cn_font') or '未找到'}"
             f"{'（PDF 将降级内置 CID 字体）' if not p.get('cn_font_ok') else ''}")

    L.append("")
    L.append("◆ 结论")
    if r["ok"]:
        L.append("  ✓ 环境可用，可以执行分析命令")
    else:
        L.append("  ✗ 环境不可用")
    for n in r["notes"]:
        L.append(f"    - {n}")
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="preflight",
        description="gold-advisor 运行环境探测（解释器/依赖/数据源/路径）")
    p.add_argument("--json", action="store_true", help="机器可读输出")
    p.add_argument("--check", action="store_true",
                   help="只输出退出码（0=可用，1=不可用）")
    p.add_argument("--no-network", action="store_true",
                   help="跳过网络探测（纯本地体检）")
    a = p.parse_args(argv)

    if a.no_network:
        os.environ["GOLD_ADVISOR_OFFLINE"] = "1"
    r = run_probe()
    if a.check:
        return 0 if r["ok"] else 1
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    else:
        try:
            print(render(r))
        except Exception:  # noqa: BLE001
            print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
