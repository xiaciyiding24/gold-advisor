#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gold-advisor 命令行入口（gold_cli.py）

用法示例:
  python scripts/gold_cli.py fetch --instruments GC,XAU --days 120
  python scripts/gold_cli.py quote --instruments GC
  python scripts/gold_cli.py factors --instruments GC
  python scripts/gold_cli.py analyze --instruments GC,XAU --mc-paths 500
  python scripts/gold_cli.py history --span 200y
  python scripts/gold_cli.py daily                    # 每日例行（数据入库+跟进+分析）
  python scripts/gold_cli.py daily --status           # 只看状态
  python scripts/gold_cli.py followup                 # 跟进分析（自动复盘+校准）
  python scripts/gold_cli.py backtest --horizon all --models technical,ensemble
  python scripts/gold_cli.py track --stats
  python scripts/gold_cli.py report --format word --depth standard

执行前建议先跑 `python scripts/preflight.py` 确认解释器与依赖可用
（本机 `python` 可能指向不含 pandas/numpy 的捆绑解释器）。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# 不写 .pyc：本 skill 包会被上传/分发，__pycache__ 里的 .pyc 会被上传
# 系统判为"不支持的文件类型"直接拒收。必须在 import gold_advisor 之前设置。
sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from gold_advisor import VERSION, config, instruments as inst  # noqa: E402
from gold_advisor import data_prices as prices # noqa: E402
from gold_advisor import data_price_store as price_store # noqa: E402
from gold_advisor import data_long_history as lh # noqa: E402
from gold_advisor import factors_engine as engine # noqa: E402
from gold_advisor import kb_forecast_store as forecast_store # noqa: E402
from gold_advisor import kb_followup as followup # noqa: E402
from gold_advisor import models_backtest as backtest # noqa: E402
from gold_advisor.models_horizons import ORDER # noqa: E402


def _main_instruments(arg: str) -> list:
    if arg:
        return [x.strip().upper() for x in arg.split(",") if x.strip()]
    return [i["id"] for i in inst.list_instruments()]


def _print_fc_summary(fc: dict) -> None:
    if not fc.get("ok"):
        print(f"[{fc.get('iid')}] 分析失败: {fc.get('error')}")
        return
    print(f"\n◆ {fc['name']} ({fc['iid']}) 现价 {fc['spot']} "
          f"{fc['currency']} ｜ 因子 {fc['factor_total']:+} "
          f"{fc['factor_signal']} ｜ 置信度 {fc['confidence']}"
          f"{' ｜ 已存证#' + str(fc['store_id']) if fc.get('store_id') else ''}"
          f"{' ｜ 投研经理已判' if fc.get('judged') else ''}")
    # 数据质量披露：低于 live 必须显著提示（样例假数据的结论不可用于决策）
    q = fc.get("data_quality") or "none"
    if q != "live":
        from gold_advisor.data_prices import quality_warning
        warn = quality_warning(q, fc.get("data_source", ""))
        print(f"  ⚠ 数据质量 {q}"
              f"{'（' + str(fc.get('data_source')) + '）' if fc.get('data_source') else ''}"
              f"｜数据日 {fc.get('as_of', '?')}")
        if warn:
            print(f"  {warn}")
    for h, hd in fc["horizons"].items():
        print(f"  {hd['zh']}: {hd['direction'].upper():7s} "
              f"预期{hd['expected_ret_pct']:+.2f}% "
              f"P10~P90 [{hd['p10_pct']:+.2f}% ~ {hd['p90_pct']:+.2f}%] "
              f"胜率{hd['prob_up']:.0%} "
              f"目标 {hd['target_range'][0]}~{hd['target_range'][1]}")
    if fc.get("pm_review"):
        pm = fc["pm_review"]
        print(f"  ▸ 投研经理: {pm['rationale']}")
        if pm.get("key_risks"):
            print(f"  ▸ 关键风险: {'；'.join(pm['key_risks'])}")
        if pm.get("dissent"):
            print(f"  ▸ 少数派异议: {pm['dissent']}")
    inv = fc.get("invalidation") or {}
    if inv.get("level"):
        print(f"  ▸ 失效位: {inv['level']}（{inv['note']}）")


# ── 子命令实现 ──

def cmd_fetch(a):
    for iid in _main_instruments(a.instruments):
        try:
            r = prices.fetch_history(iid, days=a.days, refresh=a.refresh)
        except KeyError as e:
            print(f"{iid:18s} {e.args[0] if e.args else '未知标的'}")
            continue
        n = len(r.get("rows") or [])
        print(f"{iid:18s} {r.get('name', ''):12s} "
              f"rows={n:4d} source={r.get('source')} "
              f"quality={r.get('data_quality')} as_of={r.get('as_of')}")
        if r.get("backend_errors"):
            for e in r["backend_errors"]:
                print(f"    ! {e}")


def cmd_quote(a):
    for iid in _main_instruments(a.instruments):
        q = prices.fetch_quote(iid)
        if q:
            print(f"{iid:18s} {q.get('price')} {q.get('currency', '')} "
                  f"{q.get('chg_pct', 0):+.2%} [{q.get('source')}]")
        else:
            print(f"{iid:18s} 无行情")


def cmd_factors(a):
    out = {}
    for iid in _main_instruments(a.instruments):
        r = engine.score_all(iid)
        out[iid] = r
        print(f"\n◆ {iid} 因子总分 {r['total']:+} → {r['signal']} "
              f"（数据覆盖 {r['data_coverage']:.0%}）")
        for f in r["factors"]:
            mark = "✓" if f.get("data_ok") else "✗"
            print(f"  [{mark}] {f['name']:8s} {f['score']:+7.1f}  "
                  f"{f.get('note', '')}")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


def cmd_analyze(a):
    from gold_advisor.pipeline import analyze_batch
    pm_view = None
    if a.pm_rationale:
        pm_view = {"rationale": a.pm_rationale}
    results = analyze_batch(_main_instruments(a.instruments),
                            horizons=(a.horizons.split(",")
                                      if a.horizons else None),
                            mc_paths=a.mc_paths,
                            save=not a.no_save, pm_view=pm_view)
    for iid, fc in results.items():
        _print_fc_summary(fc)
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=1, default=str))


def cmd_history(a):
    r = lh.analyze_span(a.span, use_live_splice=a.live)
    if "error" in r:
        print(r["error"], r.get("hint", ""))
        return
    print(f"\n◆ 黄金长史 {r['span']}（{r['start']['date']} → "
          f"{r['end']['date']}，{r['years']:.0f} 年）")
    print(f"  名义: {r['total_chg_pct']:+,.1f}% ｜ CAGR {r['cagr_pct']:+.2f}%/年"
          f" ｜ 最大回撤 {r['max_drawdown_pct']:.1f}%")
    if r.get("real_total_chg_pct") is not None:
        print(f"  实际(通胀调整): {r['real_total_chg_pct']:+,.1f}%"
              + (f" ｜ 实际CAGR {r['real_cagr_pct']:+.2f}%/年"
                 if r.get("real_cagr_pct") is not None else ""))
    if r.get("best_year"):
        print(f"  最好年份 {r['best_year']['year']} "
              f"({r['best_year']['chg_pct']:+.1f}%) ｜ 最差 "
              f"{r['worst_year']['year']} ({r['worst_year']['chg_pct']:+.1f}%)")
    for note in r.get("regimes_covered") or []:
        print(f"  · 覆盖时代: {note}")
    if r.get("fixed_price_warning"):
        print(f"  ⚠ {r['fixed_price_warning']}")
    if a.json:
        print(json.dumps(r, ensure_ascii=False, default=str))


def cmd_track(a):
    if a.stats:
        stats = forecast_store.hit_stats(iid=a.iid, horizon=a.horizon)
        print(json.dumps(stats, ensure_ascii=False, indent=1))
        return
    if a.resolve is not None:
        if not a.iid or a.resolve == "":
            print("--resolve 需要 --iid 与现价: track --iid GC --resolve 2712.5")
            return
        due = forecast_store.due_forecasts(iid=a.iid)
        if not due:
            print(f"{a.iid} 无到期待复盘预测")
            return
        for d in due:
            r = forecast_store.resolve_forecast(d["id"], float(a.resolve))
            mark = "✓命中" if r and r["hit"] else "✗失手"
            print(f"#{d['id']} {d['iid']} {d['horizon']} 预测"
                  f"{d['expected_ret_pct']:+.2f}% 实现 {r['realized_ret_pct']:+.2f}% "
                  f"→ {mark}")
        return
    rows = forecast_store.recent_forecasts(limit=a.limit)
    if not rows:
        print("暂无预测存证（先跑 analyze）")
        return
    for r in rows:
        print(f"#{r['id']} {r['created_at'][:10]} {r['iid']} {r['horizon']} "
              f"{r['direction']} 预期{r['expected_ret_pct']:+.2f}% "
              f"P50 {r['p50_pct']:+.2f}%")


def cmd_backtest(a):
    horizons = (ORDER if a.horizon == "all" else [a.horizon])
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    for iid in _main_instruments(a.instruments):
        try:
            merged = price_store.merge_with_live(iid, days=a.lookback,
                                                 refresh=False)
            rows = price_store.get_history(iid) if merged["total"] else []
        except KeyError as e:
            print(f"{iid}: {e.args[0]}")
            continue
        closes = [r["close"] for r in rows if r.get("close")]
        print(f"\n◆ {iid} 回测（本地库 {len(closes)} 根K线，"
              f"folds={a.folds}，长周期样本不足时自动折减）")
        rep = backtest.backtest_report(closes, folds=a.folds,
                                       horizons=horizons, models=models)
        n_saved = 0
        if a.save:
            n_saved = forecast_store.save_backtest_rows(
                backtest.report_to_rows(rep, iid))
        for h in horizons:
            for m in models:
                o = rep.get(h, {}).get(m) or {}
                if o.get("hit_rate") is None:
                    extra = o.get("folds_reduced_to")
                    print(f"  {h:3s} {m:10s} {o.get('error', '无结果')}"
                          + (f"（已折减至{extra}折）" if extra else ""))
                else:
                    note = (f"；折减至{o['folds_reduced_to']}折"
                            if o.get("folds_reduced_to") else "")
                    print(f"  {h:3s} {m:10s} 命中率 {o['hit_rate']:.0%} "
                          f"（{o['hits']}/{o['n']}）MAE {o['mae_pct']:.2f}%"
                          f"{note}")
        if a.save:
            print(f"  已落库 {n_saved} 条回测结果")


def cmd_daily(a):
    """每日例行：数据入库 → 到期复盘 → 新预测 → 统计（→ 报告）。"""
    iids = _main_instruments(a.instruments)
    if a.status:
        print("◆ 价格库覆盖情况")
        for c in price_store.coverage():
            print(f"  {c['iid']:18s} {c['n']:5d} 行  "
                  f"{c['first']} → {c['last']}")
        due = forecast_store.due_forecasts()
        print(f"◆ 到期待复盘: {len(due)} 条")
        stats = forecast_store.hit_stats()
        if stats.get("n"):
            print(f"◆ 历史命中率: {stats['hit_rate']:.0%}"
                  f"（{stats['hits']}/{stats['n']}）")
        return

    # 1) 每日数据获取并累积入库
    print(f"◆ 每日数据获取（{len(iids)} 个标的，回看 {a.days} 日）")
    for iid in iids:
        try:
            m = price_store.merge_with_live(iid, days=a.days,
                                            refresh=not a.no_refresh)
        except KeyError as e:
            print(f"  {iid}: {e.args[0]}")
            continue
        except Exception as e:  # noqa: BLE001 单标的失败不阻断
            print(f"  {iid}: 数据获取失败 {e}")
            continue
        print(f"  {iid:18s} 本地库 {m['total']:5d} 行（新增 {m['new']:3d}）"
              f" 最新 {m['last']} [{m['source']}]")

    # 2) 跟进：自动复盘到期预测
    summary = followup.followup_summary(iids=iids)
    resolved = summary["resolved"]
    if resolved:
        hits = sum(r["hit"] for r in resolved)
        print(f"◆ 跟进复盘: {len(resolved)} 条到期，命中 {hits}"
              f"（{hits / len(resolved):.0%}）")
        for r in resolved[:a.show]:
            mark = "✓" if r["hit"] else "✗"
            print(f"  [{mark}] {r['iid']} {r['horizon']} 预测"
                  f"{r['predicted_ret_pct']:+.2f}% 实现"
                  f"{r['realized_ret_pct']:+.2f}%")
    else:
        print("◆ 跟进复盘: 无到期预测")

    # 3) 当日新预测（存证，喂给未来的跟踪闭环）
    if not a.no_analyze:
        from gold_advisor.pipeline import analyze_batch
        print("◆ 当日分析")
        results = analyze_batch(iids, mc_paths=a.mc_paths)
        for iid, fc in results.items():
            _print_fc_summary(fc)

    # 4) 跟踪质量总览
    ov = summary.get("overall") or {}
    if ov.get("n"):
        print(f"◆ 跟踪质量: 命中率 {ov['hit_rate']:.0%}"
              f"（{ov['hits']}/{ov['n']}），待复盘 {summary['pending']} 条")
        for h, v in sorted((ov.get("by_horizon") or {}).items()):
            if v.get("n"):
                print(f"    {h}: {v['hit_rate']:.0%}（{v['n']}）")

    # 5) 可选：跟进分析落盘 + 报告
    if a.markdown:
        from gold_advisor.config import resolve_output_dir
        out = resolve_output_dir() / (
            f"followup_{datetime.now().strftime('%Y%m%d_%H%M')}.md")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(followup.summary_markdown(summary),
                       encoding="utf-8")
        print(f"◆ 跟进分析已写出: {out}")
    if a.report:
        from gold_advisor.reports_builder import build_report
        try:
            outs = build_report(fmt=a.report_format,
                                depth=a.report_depth,
                                instruments=iids[:6],
                                mc_paths=a.mc_paths)
            for p in outs:
                print(f"◆ 报告已生成: {p}")
        except Exception as e:  # noqa: BLE001 报告失败不阻断每日任务
            print(f"◆ 报告生成失败: {e}")


def cmd_followup(a):
    """跟进分析：自动复盘 + 命中率 + 概率校准。"""
    summary = followup.followup_summary(
        iids=(_main_instruments(a.instruments) if a.instruments else None),
        auto=not a.no_auto)
    resolved = summary["resolved"]
    if resolved:
        hits = sum(r["hit"] for r in resolved)
        print(f"◆ 自动复盘 {len(resolved)} 条，命中 {hits}"
              f"（{hits / len(resolved):.0%}）")
        for r in resolved:
            mark = "✓" if r["hit"] else "✗"
            print(f"  [{mark}] {r['iid']:6s} {r['horizon']:3s} "
                  f"预测{r['predicted_ret_pct']:+.2f}% "
                  f"实现{r['realized_ret_pct']:+.2f}%")
    elif not a.no_auto:
        print("◆ 无到期待复盘预测")
    ov = summary["overall"]
    if ov.get("n"):
        print(f"◆ 总命中率 {ov['hit_rate']:.0%}（{ov['hits']}/{ov['n']}）"
              f"｜平均预测 {ov['avg_predicted_ret_pct']}% "
              f"vs 平均实现 {ov['avg_realized_ret_pct']}%")
        for h, v in sorted((ov.get("by_horizon") or {}).items()):
            if v.get("n"):
                print(f"    {h}: {v['hit_rate']:.0%}（{v['n']}）")
    else:
        print("◆ 暂无已复盘预测（先跑 analyze/daily 积累）")
    for iid, st in sorted((summary["by_iid"] or {}).items()):
        print(f"  {iid:8s} 命中率 {st['hit_rate']:.0%}（{st['n']}）")
    cal = summary["calibration"]
    if cal.get("n"):
        print("◆ 概率校准（预测胜率 vs 实际上涨率）")
        for b in cal["buckets"]:
            if b["n"]:
                print(f"    {b['bucket']:8s} n={b['n']:4d} "
                      f"预测{b['avg_prob']:.0%} "
                      f"实际{b['realized_up_rate']:.0%}")
    if a.markdown:
        from gold_advisor.config import resolve_output_dir
        out = resolve_output_dir() / (
            f"followup_{datetime.now().strftime('%Y%m%d_%H%M')}.md")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(followup.summary_markdown(summary),
                       encoding="utf-8")
        print(f"◆ 跟进分析已写出: {out}")


def cmd_report(a):
    from gold_advisor.reports_builder import build_report
    try:
        out = build_report(fmt=a.format, depth=a.depth,
                           instruments=_main_instruments(a.instruments),
                           out_dir=a.out, include_charts=not a.no_charts)
    except Exception as e:  # noqa: BLE001 报告失败要可见，不能裸栈
        print(f"报告生成失败: {e}")
        raise SystemExit(1)
    if not out:
        print("报告生成失败: 未产出任何文件")
        raise SystemExit(1)
    for p in out:
        print(f"报告已生成: {p}")


def cmd_acquire_data(a):
    """v1.4.0：统一数据获取（API/数据库/文件/网页），独立于原 fetch。"""
    from gold_advisor import data_acquire as da
    if a.capabilities:
        print(json.dumps(da.capability_matrix(), ensure_ascii=False, indent=2))
        return
    params = {"instrument": a.instrument, "kind": a.kind, "days": a.days,
              "refresh": a.refresh, "url": a.url, "path": a.path, "sql": a.sql}
    res = da.acquire(a.source_type, method=a.method, **params)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return
    print(f"来源={res['source_type']}/{res['method']} source={res['source']} "
          f"rows={res['row_count']} quality={res['data_quality']}")
    for e in res.get("errors") or []:
        print(f"  ! {e}")
    for w in res.get("warnings") or []:
        print(f"  ~ {w}")
    if res.get("empty_reason"):
        print(f"  ✗ 无数据: {res['empty_reason']}")


def cmd_analysis_report(a):
    """v1.4.0：四段式分析报告（文本/表格/图表描述），独立于原 report。"""
    from gold_advisor import data_acquire as da
    from gold_advisor import analysis_report as ar
    src = da.acquire(a.source_type, method=a.method,
                     instrument=a.instrument, kind=a.kind, days=a.days,
                     url=a.url, path=a.path, sql=a.sql)
    rows = src.get("rows") or []
    meta = src
    res = ar.build_analysis_report(
        rows, instrument=a.instrument,
        source_type=meta.get("source_type", ""), source=meta.get("source", ""),
        data_quality=meta.get("data_quality", ""), as_of=meta.get("as_of", ""),
        fmt=a.format)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return
    print(res["rendered"])
    if res.get("empty_reason"):
        print(f"\n⚠ {res['empty_reason']}")


def cmd_kb(a):
    from knowledge_base_cli import main as kb_main  # noqa: F401
    raise SystemExit("kb 子命令请用 scripts/kb_cli.py（见 SKILL.md）")


def main(argv=None):
    p = argparse.ArgumentParser(prog="gold_cli",
                                description=f"gold-advisor v{VERSION} "
                                            "黄金投资分析")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("fetch", help="拉取行情历史")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--days", type=int, default=250)
    sp.add_argument("--refresh", action="store_true")
    sp.set_defaults(fn=cmd_fetch)

    sp = sub.add_parser("quote", help="实时/最近行情")
    sp.add_argument("--instruments", default="")
    sp.set_defaults(fn=cmd_quote)

    sp = sub.add_parser("factors", help="八因子打分")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_factors)

    sp = sub.add_parser("analyze", help="完整分析（因子+预测+存证）")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--horizons", default="")
    sp.add_argument("--mc-paths", type=int, default=None)
    sp.add_argument("--no-save", action="store_true")
    sp.add_argument("--pm-rationale", default="",
                    help="投研经理结论（结构化判断走 SKILL.md 工作流）")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_analyze)

    sp = sub.add_parser("history", help="长史分析（最长200年）")
    sp.add_argument("--span", default="200y")
    sp.add_argument("--live", action="store_true", help="拼接实时行情")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_history)

    sp = sub.add_parser("track", help="预测存证/到期复盘/命中率")
    sp.add_argument("--stats", action="store_true")
    sp.add_argument("--iid", default=None)
    sp.add_argument("--horizon", default=None)
    sp.add_argument("--resolve", default=None,
                    help="到期复盘: 传入现价")
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(fn=cmd_track)

    sp = sub.add_parser("backtest", help="walk-forward 回测（本地库长历史）")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--horizon", default="1m",
                    help="1w/1m/3m/6m/1y 或 all")
    sp.add_argument("--models", default="technical,ensemble",
                    help="technical/momentum/arima/ensemble 逗号分隔")
    sp.add_argument("--folds", type=int, default=6)
    sp.add_argument("--lookback", type=int, default=600,
                    help="本地库+行情合并回看天数")
    sp.add_argument("--save", action="store_true", help="结果落库")
    sp.set_defaults(fn=cmd_backtest)

    sp = sub.add_parser("daily", help="每日例行：数据入库+跟进复盘+新预测")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--days", type=int, default=400,
                    help="行情回看天数（默认400，与预测引擎缓存桶对齐）")
    sp.add_argument("--mc-paths", type=int, default=500)
    sp.add_argument("--no-analyze", action="store_true",
                    help="跳过当日新预测")
    sp.add_argument("--no-refresh", action="store_true",
                    help="允许读缓存（默认强刷）")
    sp.add_argument("--show", type=int, default=8, help="复盘明细展示条数")
    sp.add_argument("--markdown", action="store_true",
                    help="跟进分析另存 markdown")
    sp.add_argument("--report", action="store_true",
                    help="顺带生成 quick word 报告")
    sp.add_argument("--report-format", default="word",
                    choices=["word", "pdf", "ppt"])
    sp.add_argument("--report-depth", default="quick",
                    choices=["quick", "standard", "deep"])
    sp.add_argument("--status", action="store_true", help="只看状态不执行")
    sp.set_defaults(fn=cmd_daily)

    sp = sub.add_parser("followup", help="跟进分析：自动复盘+命中率+校准")
    sp.add_argument("--instruments", default="")
    sp.add_argument("--no-auto", action="store_true",
                    help="不自动复盘，只看统计")
    sp.add_argument("--markdown", action="store_true",
                    help="跟进分析另存 markdown")
    sp.set_defaults(fn=cmd_followup)

    sp = sub.add_parser("report", help="生成 Word/PDF/PPT 报告")
    sp.add_argument("--format", default="word",
                    choices=["word", "pdf", "ppt"])
    sp.add_argument("--depth", default=None,
                    choices=["quick", "standard", "deep"])
    sp.add_argument("--instruments", default="")
    sp.add_argument("--out", default="")
    sp.add_argument("--no-charts", action="store_true")
    sp.set_defaults(fn=cmd_report)

    sp = sub.add_parser("acquire-data", help="v1.4.0 获取数据（api/database/file/web）")
    sp.add_argument("--source-type", default="api",
                    choices=["api", "database", "file", "web"])
    sp.add_argument("--method", default="", help="留空用来源默认方式")
    sp.add_argument("--instrument", default="GC")
    sp.add_argument("--kind", default="history", choices=["history", "quote"])
    sp.add_argument("--days", type=int, default=250)
    sp.add_argument("--refresh", action="store_true")
    sp.add_argument("--url", default="")
    sp.add_argument("--path", default="")
    sp.add_argument("--sql", default="")
    sp.add_argument("--capabilities", action="store_true",
                    help="列出来源类型/方式/触发条件与约束")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_acquire_data)

    sp = sub.add_parser("analysis-report", help="v1.4.0 生成分析报告（四段式）")
    sp.add_argument("--instrument", default="GC")
    sp.add_argument("--source-type", default="api",
                    choices=["api", "database", "file", "web"])
    sp.add_argument("--method", default="")
    sp.add_argument("--kind", default="history")
    sp.add_argument("--days", type=int, default=250)
    sp.add_argument("--url", default="")
    sp.add_argument("--path", default="")
    sp.add_argument("--sql", default="")
    sp.add_argument("--format", default="text",
                    choices=["text", "table", "chart_description"])
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_analysis_report)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
