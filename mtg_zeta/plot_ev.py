"""Draw the expected-value charts from data/ev.json.

Run:  python -m mtg_zeta.plot_ev [--theme light|dark|both] [--format png|svg|both]
                                 [--dpi 200] [--out DIR]

Writes one image per figure into docs/charts/<theme>/, sized and coloured to
drop straight into the README or a blog post.

The plates are the same sheet of paper the simulator is printed on: warm stock
and black toner in light, the negative of that in dark. Rarity is an ordered
scale, so it gets a single-hue ordinal ramp -- light to dark with rarity --
rather than four unrelated colours; the ramp is stepped for each ground
separately rather than flipped.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .config import DOCS_DIR, PACK_PRICE_USD

log = logging.getLogger(__name__)

# The display face has no bold cut; the regular one is already heavy enough,
# and the fallback warning per title is noise.
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

CHART_DIR = DOCS_DIR / "charts"

RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

# --- Palettes ----------------------------------------------------------------
# Lifted from web/style.css so the plates and the simulator are one design.
# The rarity ramps are stepped against their own ground: each clears 2:1 on the
# panel it is drawn on, keeps its lightness order, and stays inside one hue.

THEMES = {
    "light": {
        "page": "#dcd6c4",
        "panel": "#ebe6d8",
        "ink": "#17150f",
        "ink_dim": "#5b5648",
        "ink_mute": "#86806e",
        "grid": "#cec7b5",
        "rule": "#bdb6a1",
        "accent": "#b0500d",
        "rarity": {
            "common": "#b8913a",
            "uncommon": "#93691c",
            "rare": "#6b4810",
            "mythic": "#3f2707",
        },
    },
    "dark": {
        "page": "#0b0b0b",
        "panel": "#1c1c19",
        "ink": "#f4f2ec",
        "ink_dim": "#a8a49a",
        "ink_mute": "#807c72",
        "grid": "#2a2926",
        "rule": "#35342f",
        "accent": "#e58b3c",
        "rarity": {
            "common": "#6d4b11",
            "uncommon": "#98701f",
            "rare": "#c39638",
            "mythic": "#eaca86",
        },
    },
}

# The simulator's own faces, with fallbacks for a machine that has neither.
DISPLAY_FACE = ["Franklin Gothic Medium", "Arial Narrow", "DejaVu Sans"]
DATA_FACE = ["Courier New", "DejaVu Sans Mono"]

FIGURE_WIDTH = 9.0  # inches; 1800 px at the default dpi


# --- Chrome ------------------------------------------------------------------


def money(v: float, dp: int = 2) -> str:
    return f"${v:,.{dp}f}"


def prose(text: str) -> str:
    """Escape dollar signs so matplotlib does not read a pair as mathtext.

    Any string with two of them -- "$16 to $39" -- otherwise renders the
    middle in italic maths and drops the signs entirely.
    """
    return text.replace("$", r"\$")


def money0(v: float) -> str:
    return f"${v:,.0f}"


def apply_theme(theme: dict[str, Any]) -> None:
    """rcParams for one ground. Everything else reads colours off `theme`."""
    plt.rcParams.update(
        {
            "figure.facecolor": theme["page"],
            "axes.facecolor": theme["panel"],
            "savefig.facecolor": theme["page"],
            "text.color": theme["ink"],
            "axes.labelcolor": theme["ink_mute"],
            "axes.edgecolor": theme["rule"],
            "xtick.color": theme["ink_mute"],
            "ytick.color": theme["ink_mute"],
            "xtick.labelcolor": theme["ink_mute"],
            "ytick.labelcolor": theme["ink_mute"],
            "font.family": DATA_FACE,
            "font.size": 10,
            "axes.titlesize": 15,
            "axes.labelsize": 9,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "legend.frameon": False,
            "legend.fontsize": 9,
            # Hairline, solid, one step off the surface. Never dashed.
            "grid.color": theme["grid"],
            "grid.linewidth": 0.8,
            "grid.linestyle": "-",
            "axes.axisbelow": True,
            "figure.constrained_layout.use": True,
            "figure.constrained_layout.h_pad": 0.06,
            "figure.constrained_layout.w_pad": 0.06,
        }
    )


def money_axis(ax, axis: str = "x") -> None:
    """Whole-dollar ticks on round steps.

    The default locator is happy to place ticks every $2.50, which a
    whole-dollar formatter then renders as "$0 $2 $5 $8" -- ticks that look
    unevenly spaced because the labels lost the halves.
    """
    target = ax.xaxis if axis == "x" else ax.yaxis
    target.set_major_locator(MaxNLocator(nbins=7, steps=[1, 2, 5, 10]))
    target.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))


def frame(ax, theme: dict[str, Any], axis: str = "x") -> None:
    """Strip the box down to one baseline and a recessive grid."""
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    keep = "bottom" if axis == "x" else "left"
    ax.spines[keep].set_visible(True)
    ax.spines[keep].set_linewidth(1)
    ax.spines[keep].set_color(theme["rule"])
    ax.tick_params(length=0, pad=6)


def title_block(ax, theme: dict[str, Any], title: str, subtitle: str) -> None:
    """Title and a one-line standfirst, both left-aligned above the plot."""
    ax.set_title(
        prose(title),
        loc="left",
        pad=26,
        fontfamily=DISPLAY_FACE,
        fontweight="bold",
        color=theme["ink"],
    )
    ax.annotate(
        prose(subtitle),
        xy=(0, 1),
        xytext=(0, 12),
        xycoords="axes fraction",
        textcoords="offset points",
        va="bottom",
        ha="left",
        fontsize=9.5,
        color=theme["ink_dim"],
    )


def footnote(fig, theme: dict[str, Any], text: str) -> None:
    fig.supxlabel(
        prose(text),
        x=0.0,
        ha="left",
        fontsize=8.5,
        color=theme["ink_mute"],
    )


def rarity_legend(ax, theme: dict[str, Any], only=RARITY_ORDER, **kwargs) -> None:
    """Key for the rarity ramp, listing only the rarities actually drawn."""
    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=theme["rarity"][r], edgecolor="none")
        for r in only
    ]
    ax.legend(
        handles,
        [r.title() for r in only],
        labelcolor=theme["ink_dim"],
        handlelength=1.1,
        handleheight=1.1,
        **kwargs,
    )


# --- Figures -----------------------------------------------------------------
# Each takes the report and a theme and returns a finished Figure.


def fig_distribution(report: dict, theme: dict) -> plt.Figure:
    """Where half a million simulated packs actually landed."""
    market = report["tiers"]["market"]
    dist = market["distribution"]
    hist = dist["histogram"]
    counts, width, cap = hist["counts"], hist["width"], hist["cap"]
    total = hist["total"]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.9))

    shares = [c / total * 100 for c in counts]
    lefts = [i * width for i in range(len(counts))]

    # Every bar but the last is one $2.50 bin; the last collects the tail.
    ax.bar(
        lefts[:-1],
        shares[:-1],
        width=width * 0.86,
        align="edge",
        color=theme["ink"],
        alpha=0.82,
        linewidth=0,
    )
    ax.bar(
        [lefts[-1]],
        [shares[-1]],
        width=width * 0.86,
        align="edge",
        color=theme["rarity"]["mythic"],
        linewidth=0,
        label=f"${cap:.0f} and up",
    )

    mean = market["exact"]["total"]
    median = dist["percentiles"]["50"]
    top = max(shares) * 1.22

    for value, label, colour, side in (
        (median, f"Median {money(median)}", theme["ink_dim"], "right"),
        (mean, f"Mean {money(mean)}", theme["accent"], "left"),
    ):
        ax.axvline(value, color=colour, linewidth=1.6, zorder=3)
        ax.annotate(
            label,
            xy=(value, top * 0.94),
            xytext=(6 if side == "left" else -6, 0),
            textcoords="offset points",
            ha="left" if side == "left" else "right",
            va="top",
            fontsize=10,
            color=colour,
        )

    ax.annotate(
        f"{shares[-1]:.1f}% of packs",
        xy=(lefts[-1], shares[-1]),
        xytext=(-8, 8),
        textcoords="offset points",
        ha="right",
        fontsize=9,
        color=theme["ink_dim"],
    )

    ax.set_xlim(0, cap + width)
    ax.set_ylim(0, top)
    ax.set_xticks(range(0, int(cap) + 1, 25))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}" + ("+" if v >= cap else "")))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y")
    ax.set_xlabel("PACK VALUE, MARKET PRICES", loc="left", labelpad=10)
    frame(ax, theme)

    title_block(
        ax,
        theme,
        "A Zeta Booster costs $19.92 and has an EV of 32.50",
        f"{report['packs']:,} simulated packs, in $2.50 buckets. The last bar is every pack over ${cap:.0f}.",
    )
    footnote(
        fig,
        theme,
        f"{dist['share_below_mean'] * 100:.0f}% of packs come in below the mean. "
        f"Middle half {money0(dist['percentiles']['25'])}-{money0(dist['percentiles']['75'])}.",
    )
    return fig


def fig_slots(report: dict, theme: dict) -> plt.Figure:
    """Which of the seven cards carries the pack."""
    market = report["tiers"]["market"]
    exact = market["exact"]
    total = exact["total"]
    means = exact["pool_means"]

    slots = exact["slots"]
    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 3.6))

    # One bar per slot rather than one stacked bar for the pack: the common
    # slot is 7% of the pack and far narrower than its own caption, so hanging
    # labels off segment edges puts them on top of each other. As rows, the
    # captions are y-ticks and cannot collide. Each row is still split by the
    # rarity it draws, which is the only way to see that the wildcard is
    # mostly a fourth common.
    ys = list(range(len(slots)))[::-1]
    gap = total * 0.002

    for y, slot in zip(ys, slots):
        x = 0.0
        for rarity in RARITY_ORDER:
            odds = slot["odds"].get(rarity, 0.0)
            if not odds:
                continue
            value = slot["count"] * odds * means[rarity]
            ax.barh(
                y,
                value - gap,
                left=x,
                height=0.42,
                color=theme["rarity"][rarity],
                linewidth=0,
            )
            x += value

        ax.annotate(
            f"{money(slot['ev'])}   {slot['ev'] / total * 100:.0f}%",
            xy=(slot["ev"], y),
            xytext=(9, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=theme["ink_dim"],
        )

    ax.set_yticks(ys)
    ax.set_yticklabels(
        [f"{s['count']}x {s['label']}" for s in slots],
        color=theme["ink"],
        fontsize=10,
    )
    ax.set_xlim(0, max(s["ev"] for s in slots) * 1.2)
    money_axis(ax)
    ax.grid(axis="x")
    ax.set_xlabel("EXPECTED DOLLARS PER PACK", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    rarity_legend(ax, theme, loc="lower right", ncols=2)

    title_block(
        ax,
        theme,
        "Two thirds of the pack is a single card",
        f"Each slot's exact contribution to the {money(total)}, split by the rarity it draws.",
    )
    footnote(
        fig,
        theme,
        f"The wildcard is a rare or better only {report['odds']['two_rare_plus'] * 100:.0f}% of the time, "
        "so most of the time it is a fourth common.",
    )
    return fig


def fig_breakeven(report: dict, theme: dict) -> plt.Figure:
    """The chance a pack contains at least what it cost."""
    market = report["tiers"]["market"]
    dist = market["distribution"]
    xs = [p for p, _ in dist["survival"]]
    ys = [s * 100 for _, s in dist["survival"]]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.6))

    ax.fill_between(xs, ys, color=theme["ink"], alpha=0.10, linewidth=0)
    ax.plot(xs, ys, color=theme["ink"], linewidth=2, solid_joinstyle="round")

    # Label a few prices rather than every point on the curve.
    mean = market["exact"]["total"]
    lookup = dict(dist["survival"])
    for price in (20, mean, 50, 75):
        odds = lookup.get(round(price * 2) / 2, 0) * 100
        accent = abs(price - mean) < 0.01
        ax.plot(
            [price],
            [odds],
            marker="o",
            markersize=8,
            color=theme["accent"] if accent else theme["ink"],
            markeredgecolor=theme["panel"],
            markeredgewidth=2,
            zorder=4,
        )
        ax.annotate(
            (f"{money(price)} → {odds:.0f}%  (the mean)" if accent else f"{money0(price)} → {odds:.0f}%"),
            xy=(price, odds),
            xytext=(10, 10),
            textcoords="offset points",
            fontsize=10,
            color=theme["accent"] if accent else theme["ink_dim"],
        )

    ax.set_xlim(0, xs[-1])
    ax.set_ylim(0, 104)
    ax.set_xticks(range(0, int(xs[-1]) + 1, 20))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y")
    ax.set_xlabel("PACK PRICE PAID", loc="left", labelpad=10)
    frame(ax, theme)

    title_block(
        ax,
        theme,
        "The odds you get your money back",
        "Share of packs holding at least a given amount of card, at market prices.",
    )
    footnote(
        fig,
        theme,
        f"The curve flattens past $75: nearly every pack above $100 is the same pack, "
        f"one holding {market['cards'][0]['name']}.",
    )
    return fig


def fig_pools(report: dict, theme: dict) -> plt.Figure:
    """Every card in the set, priced, on a log scale."""
    market = report["tiers"]["market"]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.4))

    for row, rarity in enumerate(RARITY_ORDER):
        y = len(RARITY_ORDER) - 1 - row
        cards = [c for c in market["cards"] if c["rarity"] == rarity]
        stats = market["pools"][rarity]

        ax.axhline(y, color=theme["grid"], linewidth=0.8, zorder=1)

        # Same price, same x -- so the jitter is vertical only, and seeded off
        # the card's own index so a rebuild draws the identical plate.
        for i, card in enumerate(cards):
            offset = (((i * 2654435761) % 1000) / 1000 - 0.5) * 0.46
            ax.plot(
                [card["price"]],
                [y + offset],
                marker="o",
                markersize=6,
                color=theme["rarity"][rarity],
                markeredgecolor=theme["panel"],
                markeredgewidth=1.2,
                alpha=0.95,
                zorder=3,
            )

        ax.plot(
            [stats["median"], stats["median"]],
            [y - 0.34, y + 0.34],
            color=theme["ink"],
            linewidth=2,
            zorder=4,
        )
        ax.plot(
            [stats["mean"], stats["mean"]],
            [y - 0.30, y + 0.30],
            color=theme["ink_dim"],
            linewidth=2,
            linestyle=(0, (2, 2)),
            zorder=4,
        )

    ax.set_xscale("log")
    ax.set_xlim(0.008, 260)
    ax.set_ylim(-0.7, len(RARITY_ORDER) - 0.3)
    ax.set_yticks(range(len(RARITY_ORDER)))
    ax.set_yticklabels(
        [
            f"{r.title()}\nn = {market['pools'][r]['n']}"
            for r in reversed(RARITY_ORDER)
        ],
        color=theme["ink"],
        fontsize=10,
    )
    ax.set_xticks([0.01, 0.1, 1, 10, 100])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:g}"))
    ax.minorticks_off()
    ax.grid(axis="x")
    ax.set_xlabel("MARKET PRICE, LOG SCALE", loc="left", labelpad=10)
    frame(ax, theme)

    handles = [
        plt.Line2D([], [], color=theme["ink"], linewidth=2, label="Median"),
        plt.Line2D([], [], color=theme["ink_dim"], linewidth=2, linestyle=(0, (2, 2)), label="Mean"),
    ]
    ax.legend(handles=handles, loc="lower left", labelcolor=theme["ink_dim"])

    title_block(
        ax,
        theme,
        f"All {report['set_size']} cards graphed and separated by rarity",
        "Every one of them is dragged by its own top card.",
    )
    footnote(
        fig,
        theme,
        f"Mythic median {money(market['pools']['mythic']['median'])} against a "
        f"{money(market['pools']['mythic']['mean'])} mean; one card is the difference.",
    )
    return fig


def fig_top_cards(report: dict, theme: dict) -> plt.Figure:
    """Price times pull rate: the dollars each card is personally worth."""
    market = report["tiers"]["market"]
    total = market["exact"]["total"]
    rows = market["cards"][:12]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 5.2))

    ys = list(range(len(rows)))[::-1]
    ax.barh(
        ys,
        [c["ev"] for c in rows],
        height=0.42,
        color=[theme["rarity"][c["rarity"]] for c in rows],
        linewidth=0,
    )

    for y, card in zip(ys, rows):
        ax.annotate(
            money(card["ev"]),
            xy=(card["ev"], y),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=theme["ink_dim"],
        )

    ax.set_yticks(ys)
    ax.set_yticklabels([c["name"] for c in rows], color=theme["ink"], fontsize=10)
    ax.set_xlim(0, rows[0]["ev"] * 1.14)
    money_axis(ax)
    ax.grid(axis="x")
    ax.set_xlabel("EXPECTED DOLLARS PER PACK", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    shown = [r for r in RARITY_ORDER if any(c["rarity"] == r for c in rows)]
    rarity_legend(ax, theme, only=shown, loc="lower right", ncols=len(shown))

    conc = market["concentration"]
    title_block(
        ax,
        theme,
        f"{conc['cards_for_half']} cards carry half the pack's value",
        "Price times the chance a pack contains it. The twelve biggest of 121.",
    )
    footnote(
        fig,
        theme,
        f"{rows[0]['name']} alone is {conc['top_n_share']['1'] * 100:.0f}% of the "
        f"{money(total)}; the top ten are {conc['top_n_share']['10'] * 100:.0f}%. Gini {conc['gini']:.2f}.",
    )
    return fig


def fig_colour(report: dict, theme: dict) -> plt.Figure:
    """Colourless is the whole set, financially."""
    market = report["tiers"]["market"]
    total = market["exact"]["total"]
    rows = list(market["by_color"].items())

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.0))

    ys = list(range(len(rows)))[::-1]
    values = [c["ev"] for _, c in rows]

    # One series, one colour -- except the bar the chart is about.
    colours = [
        theme["accent"] if i == 0 else theme["ink"] for i in range(len(rows))
    ]
    ax.barh(ys, values, height=0.42, color=colours, linewidth=0, alpha=0.9)

    for y, (name, cell) in zip(ys, rows):
        ax.annotate(
            f"{money(cell['ev'])}   {cell['ev'] / total * 100:.0f}%",
            xy=(cell["ev"], y),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=theme["ink_dim"],
        )

    ax.set_yticks(ys)
    ax.set_yticklabels(
        [f"{name.title()}  ({cell['cards']})" for name, cell in rows],
        color=theme["ink"],
        fontsize=10,
    )
    ax.set_xlim(0, max(values) * 1.2)
    money_axis(ax)
    ax.grid(axis="x")
    ax.set_xlabel("EXPECTED DOLLARS PER PACK  (CARD COUNT IN BRACKETS)", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    colourless = market["by_color"]["colorless"]
    title_block(
        ax,
        theme,
        "The value of this set is colourless",
        f"Artifacts and lands are {colourless['cards']} of the {report['set_size']} cards.",
    )
    footnote(
        fig,
        theme,
        f"They carry {colourless['ev'] / total * 100:.0f}% of the expected value — "
        "more than every coloured card in the set put together.",
    )
    return fig


def fig_liquidity(report: dict, theme: dict) -> plt.Figure:
    """What survives if the cheap cards are written off as bulk."""
    market = report["tiers"]["market"]
    total = market["exact"]["total"]
    floors = report["liquidity_floors"]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 3.8))

    labels, values, written_off = [], [], []
    for floor in floors:
        row = market["liquidity"][str(float(floor))]
        labels.append("Every card" if floor == 0 else f"Only over ${floor:.0f}")
        values.append(row["ev"])
        written_off.append(row["cards_written_off"])

    xs = range(len(labels))
    ax.bar(xs, values, width=0.42, color=theme["ink"], alpha=0.85, linewidth=0)

    for x, value, dropped in zip(xs, values, written_off):
        ax.annotate(
            money(value),
            xy=(x, value),
            xytext=(0, 7),
            textcoords="offset points",
            ha="center",
            fontsize=10,
            color=theme["ink"],
        )
        if dropped:
            ax.annotate(
                f"−{dropped} cards",
                xy=(x, 0),
                xytext=(0, 8),
                textcoords="offset points",
                ha="center",
                fontsize=9,
                color=theme["panel"],
            )

    ax.set_xticks(list(xs))
    ax.set_xticklabels(labels, color=theme["ink"], fontsize=10)
    ax.set_ylim(0, total * 1.18)
    money_axis(ax, axis="y")
    ax.grid(axis="y")
    frame(ax, theme)

    worst = market["liquidity"][str(float(floors[-1]))]
    title_block(
        ax,
        theme,
        "None of the value is hiding in bulk",
        "Pack EV recomputed with every card under the floor written off as worthless.",
    )
    footnote(
        fig,
        theme,
        f"Throw away all {worst['cards_written_off']} cards worth under ${floors[-1]:.0f} "
        f"and {money(worst['ev'])} of the {money(total)} still survives.",
    )
    return fig


def fig_completion(report: dict, theme: dict) -> plt.Figure:
    """How many packs a full set actually takes."""
    market = report["tiers"]["market"]
    cards = report["completion"]["cards"]
    # Nothing scrapes a pack price, so it rides on the report as a stated
    # input -- config's figure unless --pack-price said otherwise.
    price = report.get("pack_price", PACK_PRICE_USD)

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 3.8))

    ys = list(range(len(RARITY_ORDER)))[::-1]
    values = [cards["per_rarity"][r] for r in RARITY_ORDER]

    ax.barh(
        ys,
        values,
        height=0.42,
        color=[theme["rarity"][r] for r in RARITY_ORDER],
        linewidth=0,
    )

    for y, rarity, value in zip(ys, RARITY_ORDER, values):
        ax.annotate(
            f"{value:.0f} packs",
            xy=(value, y),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=theme["ink_dim"],
        )

    whole = cards["expected_packs"]
    ax.axvline(whole, color=theme["accent"], linewidth=1.6, zorder=3)
    # Its own band above the top bar, or the label lands outside the axes.
    ax.set_ylim(-0.55, len(RARITY_ORDER) - 0.25)
    ax.annotate(
        f"All {report['set_size']} cards: {whole:.0f} packs",
        xy=(whole, len(RARITY_ORDER) - 0.45),
        xytext=(8, 0),
        textcoords="offset points",
        va="center",
        fontsize=10,
        color=theme["accent"],
    )

    ax.set_yticks(ys)
    ax.set_yticklabels(
        [f"All {r}s" for r in RARITY_ORDER], color=theme["ink"], fontsize=10
    )
    ax.set_xlim(0, whole * 1.42)
    ax.grid(axis="x")
    ax.set_xlabel("PACKS OPENED, ON AVERAGE", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    title_block(
        ax,
        theme,
        "Collecting it by the pack is the expensive way",
        "Expected packs to see every card at least once.",
    )
    footnote(
        fig,
        theme,
        f"One of every card as singles costs {money0(market['set_total'])}. "
        f"The cost to open {whole:,.0f} packs is {money0(whole * price)}.",
    )
    return fig


FIGURES = {
    "pack-value-distribution": fig_distribution,
    "value-by-slot": fig_slots,
    "break-even-odds": fig_breakeven,
    "price-by-rarity": fig_pools,
    "top-contributors": fig_top_cards,
    "value-by-colour": fig_colour,
    "bulk-floor": fig_liquidity,
    "packs-to-complete": fig_completion,
}


# --- Driver ------------------------------------------------------------------


def draw(report: dict, theme_name: str, out_dir: Path, formats: tuple[str, ...], dpi: int) -> list[Path]:
    theme = THEMES[theme_name]
    apply_theme(theme)
    out_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for name, build in FIGURES.items():
        fig = build(report, theme)
        for suffix in formats:
            path = out_dir / f"{name}.{suffix}"
            fig.savefig(path, dpi=dpi, facecolor=theme["page"])
            written.append(path)
        plt.close(fig)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", choices=("light", "dark", "both"), default="both")
    parser.add_argument("--format", choices=("png", "svg", "both"), default="png")
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--out", type=Path, default=CHART_DIR)
    parser.add_argument(
        "--pack-price",
        type=float,
        default=PACK_PRICE_USD,
        help=f"what one booster costs, in USD (default {PACK_PRICE_USD:.2f})",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    from .analyze_ev import EV_JSON

    if not EV_JSON.exists():
        raise SystemExit(
            f"{EV_JSON} not found -- run 'python -m mtg_zeta.analyze_ev' first."
        )

    report = json.loads(EV_JSON.read_text(encoding="utf-8"))
    report["pack_price"] = args.pack_price
    themes = ("light", "dark") if args.theme == "both" else (args.theme,)
    formats = ("png", "svg") if args.format == "both" else (args.format,)

    for theme_name in themes:
        written = draw(report, theme_name, args.out / theme_name, formats, args.dpi)
        log.info("%s: wrote %d files to %s", theme_name, len(written), args.out / theme_name)


if __name__ == "__main__":
    main()
