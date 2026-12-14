#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图表构建（reports_charts.py）

matplotlib Agg；PNG 先落盘再由导出器嵌入。
单图失败只返回 None（不拖垮整个报告导出）。
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from gold_advisor.reports_fonts import register_matplotlib

CHART_DIR_NAME = "charts"


def _ensure_charts_dir(out_dir: Path) -> Path:
    d = out_dir / CHART_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_chart(fn, *args, **kwargs) -> Optional[str]:
    """执行单图构建；任何异常吞掉返回 None（记录到 stderr 由调用方展示）。"""
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 单图失败隔离
        import sys
        print(f"[chart] 跳过（{fn.__name__}: {e}）", file=sys.stderr)
        return None


def _new_fig(w=8.6, h=4.4):
    register_matplotlib()
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    return fig, ax


def chart_price_trend(rows: List[dict], title: str, out_dir: Path,
                      name: str, currency: str = "") -> Optional[str]:
    """价格走势（近 N 日收盘）。"""
    closes = [(r.get("date"), float(r["close"])) for r in rows
              if r.get("close")]
    if len(closes) < 10:
        return None
    fig, ax = _new_fig()
    try:
        xs = [c[0] for c in closes]
        ys = [c[1] for c in closes]
        ax.plot(range(len(ys)), ys, linewidth=1.4, color="#B8860B")
        step = max(1, len(xs) // 6)
        ticks = list(range(0, len(xs), step))
        ax.set_xticks(ticks)
        ax.set_xticklabels([xs[i] for i in ticks], fontsize=8)
        ax.set_title(title, fontsize=13)
        ax.set_ylabel(currency, fontsize=9)
        ax.grid(alpha=0.3)
        p = _ensure_charts_dir(out_dir) / f"{name}.png"
        fig.tight_layout()
        fig.savefig(p)
        return str(p)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def chart_factor_bars(factor_result: dict, title: str, out_dir: Path,
                      name: str) -> Optional[str]:
    """八因子横向条形图（-100~+100，正=利多）。"""
    factors = [f for f in (factor_result or {}).get("factors", [])
               if f.get("data_ok")]
    if not factors:
        return None
    fig, ax = _new_fig(w=8.6, h=0.62 * len(factors) + 1.4)
    try:
        names = [f["name"] for f in factors][::-1]
        scores = [float(f["score"]) for f in factors][::-1]
        colors = ["#C0392B" if s < 0 else "#27AE60" if s > 0 else "#7F8C8D"
                  for s in scores]
        ax.barh(names, scores, color=colors, height=0.62)
        ax.axvline(0, color="#333333", linewidth=0.8)
        ax.set_xlim(-100, 100)
        ax.set_title(title + "（正=利多黄金）", fontsize=13)
        for i, s in enumerate(scores):
            ax.text(s + (3 if s >= 0 else -3), i, f"{s:+.0f}",
                    va="center", ha="left" if s >= 0 else "right",
                    fontsize=9)
        ax.grid(alpha=0.3, axis="x")
        p = _ensure_charts_dir(out_dir) / f"{name}.png"
        fig.tight_layout()
        fig.savefig(p)
        return str(p)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def chart_forecast_fan(fc: dict, title: str, out_dir: Path,
                       name: str) -> Optional[str]:
    """分周期预测扇形：P10/P50/P90（%）随周期展开。"""
    horizons = fc.get("horizons") or {}
    order = [h for h in ("1w", "1m", "3m", "6m", "1y") if h in horizons]
    if not order:
        return None
    fig, ax = _new_fig()
    try:
        xs = range(len(order))
        p10 = [horizons[h]["p10_pct"] for h in order]
        p50 = [horizons[h]["p50_pct"] for h in order]
        p90 = [horizons[h]["p90_pct"] for h in order]
        labels = [horizons[h].get("zh", h) for h in order]
        ax.fill_between(xs, p10, p90, alpha=0.22, color="#B8860B",
                        label="P10~P90")
        ax.plot(xs, p50, marker="o", color="#B8860B", label="P50 预期")
        ax.axhline(0, color="#333333", linewidth=0.8)
        ax.set_xticks(list(xs))
        ax.set_xticklabels(labels, fontsize=10)
        ax.set_ylabel("预期涨跌幅 %", fontsize=9)
        ax.set_title(title, fontsize=13)
        ax.legend(fontsize=9)
        ax.grid(alpha=0.3)
        p = _ensure_charts_dir(out_dir) / f"{name}.png"
        fig.tight_layout()
        fig.savefig(p)
        return str(p)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def chart_long_history(span_result: dict, title: str, out_dir: Path,
                       name: str) -> Optional[str]:
    """长史价格曲线（对数轴）+ 时代分割线。"""
    series = (span_result or {}).get("price_series") or {}
    dates, prices = series.get("dates") or [], series.get("prices") or []
    if len(prices) < 10:
        return None
    fig, ax = _new_fig()
    try:
        ax.plot(range(len(prices)), prices, linewidth=1.3, color="#8B6914")
        ax.set_yscale("log")
        step = max(1, len(dates) // 8)
        ticks = list(range(0, len(dates), step))
        ax.set_xticks(ticks)
        ax.set_xticklabels([dates[i] for i in ticks], fontsize=8)
        # 时代分割线（按索引近似）
        for year, label, color in ((1934, "布雷顿森林", "#2980B9"),
                                   (1968, "自由浮动", "#27AE60")):
            idx = next((i for i, d in enumerate(dates)
                        if d[:4] >= str(year)), None)
            if idx:
                ax.axvline(idx, color=color, linestyle="--", linewidth=0.8,
                           alpha=0.7)
                ax.text(idx, prices[0], label, fontsize=8, color=color,
                        rotation=90, va="bottom")
        ax.set_title(title + "（对数轴）", fontsize=13)
        ax.set_ylabel("USD/oz", fontsize=9)
        ax.grid(alpha=0.3)
        p = _ensure_charts_dir(out_dir) / f"{name}.png"
        fig.tight_layout()
        fig.savefig(p)
        return str(p)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def chart_central_bank(purchases: List[dict], title: str, out_dir: Path,
                       name: str) -> Optional[str]:
    """世界央行年度净购金柱状图。"""
    if len(purchases) < 3:
        return None
    fig, ax = _new_fig()
    try:
        years = [str(p["year"]) for p in purchases]
        tonnes = [p["tonnes"] for p in purchases]
        colors = ["#27AE60" if t >= 0 else "#C0392B" for t in tonnes]
        ax.bar(years, tonnes, color=colors)
        ax.set_title(title, fontsize=13)
        ax.set_ylabel("吨", fontsize=9)
        ax.grid(alpha=0.3, axis="y")
        p = _ensure_charts_dir(out_dir) / f"{name}.png"
        fig.tight_layout()
        fig.savefig(p)
        return str(p)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)
