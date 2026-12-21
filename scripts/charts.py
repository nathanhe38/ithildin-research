"""House-style matplotlib charts for reports (templates/report_spec.md > Charts).

Every chart: a takeaway title, labeled axes with units, a source line, the brand accent
plus greys, thin marks, hairline solid grid, legend for 2+ series. Saved as SVG (crisp in
the PDF) and PNG.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from .config import brand  # noqa: E402

ACCENT = brand()["color"]
# fixed categorical order: accent, orange, light blue, grey, then lighter greys
SERIES = [ACCENT, "#C47A2C", "#5B9BD5", "#7F7F7F", "#B7B7B7", "#D9D9D9"]
INK, INK2, GRID = "#1A1A1A", "#595959", "#E3E3E3"
W_FULL, W_HALF = 7.0, 3.4  # inches (US Letter text width ~7")

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Georgia", "Times New Roman", "DejaVu Serif"],
    "font.size": 8, "axes.titlesize": 9.5, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.edgecolor": GRID, "axes.linewidth": 0.8, "axes.labelcolor": INK2, "axes.labelsize": 8,
    "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "grid.linestyle": "-",
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "legend.fontsize": 7.5, "lines.linewidth": 1.6, "svg.fonttype": "none", "figure.dpi": 150,
})


def _finish(fig, ax, title, source, path, xlabel=None, ylabel=None, subtitle=None):
    import textwrap
    width_in = fig.get_size_inches()[0]
    per_line = max(26, int(width_in * 10.5))  # ~9.5pt bold serif
    title = "\n".join(textwrap.wrap(title, per_line))
    src_line = "\n".join(textwrap.wrap(f"Source: {source}", int(width_in * 22)))
    ax.set_title(title, color=INK, pad=14 if subtitle else 8)
    if subtitle:
        ax.text(0, 1.015, subtitle, transform=ax.transAxes, fontsize=7.5, color=INK2, va="bottom")
    if xlabel is not None:
        ax.set_xlabel(xlabel)
    if ylabel is not None:
        ax.set_ylabel(ylabel)
    ax.set_axisbelow(True)
    n_src = src_line.count("\n") + 1
    fig.text(0.01, 0.005, src_line, fontsize=6.5, color=INK2, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.035 * n_src + 0.01, 1, 1))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path.with_suffix(".svg"))
    fig.savefig(path.with_suffix(".png"), dpi=200)
    plt.close(fig)
    return path.with_suffix(".svg")


def price_vs_benchmark(stock: pd.Series, bench: pd.Series, stock_label: str, bench_label: str,
                       title: str, source: str, path, width=W_HALF, height=1.9):
    """2-year daily close indexed to 100, with benchmark overlay (cover sidebar)."""
    j = pd.concat([stock, bench], axis=1, join="inner").dropna()
    j = j / j.iloc[0] * 100
    fig, ax = plt.subplots(figsize=(width, height))
    ax.plot(j.index, j.iloc[:, 0], color=ACCENT, lw=1.4, label=stock_label)
    ax.plot(j.index, j.iloc[:, 1], color=SERIES[3], lw=1.0, label=bench_label)
    ax.axhline(100, color=GRID, lw=0.8)
    ax.legend(loc="upper left", ncol=2, fontsize=6.5)
    ax.tick_params(axis="x", labelsize=6.5)
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    return _finish(fig, ax, title, source, path, ylabel="Indexed, start = 100")


def line(df: pd.DataFrame, title: str, source: str, path, ylabel: str, fmt="{:.0f}", width=W_FULL,
         height=2.6, label_last=True, subtitle=None):
    fig, ax = plt.subplots(figsize=(width, height))
    for i, c in enumerate(df.columns):
        ax.plot(df.index, df[c], color=SERIES[i], lw=1.8 if i == 0 else 1.3, label=str(c),
                solid_capstyle="round")
        if label_last:
            ax.annotate(fmt.format(df[c].dropna().iloc[-1]), (df[c].dropna().index[-1], df[c].dropna().iloc[-1]),
                        xytext=(4, 0), textcoords="offset points", fontsize=7, color=INK, va="center")
    if len(df.columns) > 1:
        ax.legend(loc="best")
    return _finish(fig, ax, title, source, path, ylabel=ylabel, subtitle=subtitle)


def bars(s: pd.Series, title: str, source: str, path, ylabel: str, fmt="{:,.0f}", width=W_HALF,
         height=2.3, highlight: list | None = None, projected_from=None, subtitle=None):
    """Single-series columns. highlight = labels to draw in accent (others grey);
    projected_from = first label that is an estimate (drawn hatched)."""
    fig, ax = plt.subplots(figsize=(width, height))
    x = np.arange(len(s))
    proj = False
    for i, (k, v) in enumerate(s.items()):
        if projected_from is not None and str(k) == str(projected_from):
            proj = True
        col = ACCENT if (highlight is None or k in highlight) else SERIES[4]
        ax.bar(i, v, width=0.6, color=col if not proj else "white", edgecolor=col, lw=1.0,
               hatch="////" if proj else None)
        ax.annotate(fmt.format(v), (i, v), xytext=(0, 2 if v >= 0 else -2), textcoords="offset points",
                    ha="center", fontsize=6.8, color=INK, va="bottom" if v >= 0 else "top")
    ax.set_xticks(x, [str(k) for k in s.index])
    ax.grid(axis="x", visible=False)
    ax.axhline(0, color=INK2, lw=0.6)
    lo = min(0, float(s.min()))
    if lo < 0:
        ax.set_ylim(lo * 1.35, None)
    return _finish(fig, ax, title, source, path, ylabel=ylabel, subtitle=subtitle)


def stacked(df: pd.DataFrame, title: str, source: str, path, ylabel: str, width=W_FULL, height=2.6,
            share=False, subtitle=None):
    """Stacked columns (e.g. segment revenue mix). share=True plots % of total."""
    d = df.div(df.sum(axis=1), axis=0) * 100 if share else df
    fig, ax = plt.subplots(figsize=(width, height))
    bottom = np.zeros(len(d))
    for i, c in enumerate(d.columns):
        ax.bar(range(len(d)), d[c], bottom=bottom, width=0.6, color=SERIES[i], label=str(c),
               edgecolor="white", linewidth=1.0)
        bottom += d[c].values
    ax.set_xticks(range(len(d)), [str(k) for k in d.index])
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))
    return _finish(fig, ax, title, source, path, ylabel=ylabel, subtitle=subtitle)


def football_field(rows: list[tuple[str, float, float]], price: float, target: float, currency: str,
                   title: str, source: str, path, width=W_FULL, height=2.6, target_label: str = "Target"):
    """Horizontal range bars per method, with current price and target (or value-today) lines."""
    fig, ax = plt.subplots(figsize=(width, height))
    for i, (lab, lo, hi) in enumerate(reversed(rows)):
        ax.barh(i, hi - lo, left=lo, height=0.5, color=ACCENT if "Scenario" in lab else SERIES[2])
        ax.text(lo, i, f"{lo:,.0f} ", ha="right", va="center", fontsize=6.8, color=INK)
        ax.text(hi, i, f" {hi:,.0f}", ha="left", va="center", fontsize=6.8, color=INK)
    ax.set_yticks(range(len(rows)), [r[0] for r in reversed(rows)])
    ax.axvline(price, color=INK, lw=1.0)
    ax.axvline(target, color=SERIES[1], lw=1.2)
    ymax = len(rows) - 0.4
    left_first = price <= target
    ax.text(price, ymax, f"Price {price:,.2f} ", fontsize=6.8, color=INK, va="bottom",
            ha="right" if left_first else "left")
    ax.text(target, ymax, f" {target_label} {target:,.2f}", fontsize=6.8, color=INK, va="bottom",
            ha="left" if left_first else "right")
    ax.grid(axis="y", visible=False)
    ax.set_ylim(-0.6, len(rows) + 0.2)
    lo_all = min(r[1] for r in rows + [("", price, price)])
    hi_all = max(r[2] for r in rows + [("", target, target)])
    pad = (hi_all - lo_all) * 0.12
    ax.set_xlim(lo_all - pad, hi_all + pad)
    return _finish(fig, ax, title, source, path, xlabel=f"Value per share ({currency})")


def scatter(df: pd.DataFrame, x: str, y: str, label: str, highlight: str, title: str, source: str, path,
            xlabel: str, ylabel: str, width=W_HALF, height=2.4, pct_x=False, pct_y=False):
    """Peer scatter (e.g. EV/EBITDA vs growth), target in accent, peers grey, all labeled."""
    fig, ax = plt.subplots(figsize=(width, height))
    for _, r in df.iterrows():
        hl = r[label] == highlight
        ax.scatter(r[x], r[y], s=40 if hl else 26, color=ACCENT if hl else SERIES[3],
                   edgecolor="white", linewidth=1.2, zorder=3)
        ax.annotate(r[label], (r[x], r[y]), xytext=(4, 3), textcoords="offset points", fontsize=6.5,
                    color=INK, fontweight="bold" if hl else "normal")
    if pct_x:
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    if pct_y:
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    return _finish(fig, ax, title, source, path, xlabel=xlabel, ylabel=ylabel)
