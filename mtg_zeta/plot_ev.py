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
# Each takes the report and a theme and returns a finished Figure. Titles and
# footnotes are written from the numbers, so a re-run with new prices never
# leaves a plate captioned with last month's story.


def tiers(report: dict) -> tuple[dict, dict]:
    """The Zeta tier the plates are drawn on, and the cheapest tier beside it."""
    return report["tiers"][report["primary_tier"]], report["tiers"]["cheapest"]


def pack_price(report: dict) -> float:
    # Nothing scrapes a pack price, so it rides on the report as a stated
    # input -- config's figure unless --pack-price said otherwise.
    return report.get("pack_price", PACK_PRICE_USD)


def printing_label(row: dict) -> str:
    """"Chrome Mox" for the standard printing, "Chrome Mox · negative" otherwise."""
    t = row.get("treatment")
    return row["name"] if t in (None, "standard") else f"{row['name']} · {t}"


def fig_distribution(report: dict, theme: dict) -> plt.Figure:
    """Where half a million simulated packs actually landed."""
    zeta, cheap = tiers(report)
    dist = zeta["distribution"]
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
    )

    # The same packs at cheapest-printing prices, as an outline over the bars.
    chist = cheap["distribution"]["histogram"]
    cshares = [c / chist["total"] * 100 for c in chist["counts"]]
    ax.stairs(
        cshares[:-1],
        [i * width for i in range(len(cshares))],
        color=theme["accent"],
        linewidth=1.6,
        zorder=3,
    )

    mean = zeta["exact"]["total"]
    median = dist["percentiles"]["50"]
    top = max(max(shares), max(cshares)) * 1.22

    for value, label, colour, side in (
        (median, f"Median {money(median)}", theme["ink_dim"], "right"),
        (mean, f"Mean {money(mean)}", theme["ink"], "left"),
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

    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor=theme["ink"], alpha=0.82, label="Zeta prices"),
        plt.Line2D([], [], color=theme["accent"], linewidth=1.6, label="Cheapest-printing prices"),
    ]
    ax.legend(handles=handles, loc="center right", labelcolor=theme["ink_dim"])

    ax.set_xlim(0, cap + width)
    ax.set_ylim(0, top)
    ax.set_xticks(range(0, int(cap) + 1, 25))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}" + ("+" if v >= cap else "")))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y")
    ax.set_xlabel("PACK VALUE", loc="left", labelpad=10)
    frame(ax, theme)

    title_block(
        ax,
        theme,
        f"A {money(pack_price(report))} pack holds {money(mean)} of cards on average",
        f"{report['packs']:,} simulated packs at Zeta prices, in $2.50 buckets. "
        f"At cheapest-printing prices the mean is {money(cheap['exact']['total'])}.",
    )
    footnote(
        fig,
        theme,
        f"{dist['share_below_mean'] * 100:.0f}% of packs come in below the mean. "
        f"Middle half {money0(dist['percentiles']['25'])}-{money0(dist['percentiles']['75'])}. "
        f"The last bar is every pack over ${cap:.0f}.",
    )
    return fig


def fig_slots(report: dict, theme: dict) -> plt.Figure:
    """Which of the seven cards carries the pack."""
    zeta, _ = tiers(report)
    exact = zeta["exact"]
    total = exact["total"]
    means = exact["pool_means"]

    slots = exact["slots"]
    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 3.6))

    # One bar per slot rather than one stacked bar for the pack: a narrow slot
    # is far narrower than its own caption, so hanging labels off segment edges
    # puts them on top of each other. As rows, the captions are y-ticks and
    # cannot collide. Each row is still split by the rarity it draws, which is
    # the only way to see that the wildcard is mostly a fourth common.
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
    ax.set_xlabel("EXPECTED DOLLARS PER PACK, ZETA PRICES", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    rarity_legend(ax, theme, loc="lower right", ncols=2)

    rare = next(s for s in slots if s["name"] == "rare_slot")
    low = sum(s["ev"] for s in slots if s["name"] in ("common", "uncommon"))
    title_block(
        ax,
        theme,
        f"The rare slot is {rare['ev'] / total * 100:.0f}% of the pack",
        f"Each slot's exact contribution to the {money(total)}, split by the rarity it draws.",
    )
    footnote(
        fig,
        theme,
        f"The five commons and uncommons are {low / total * 100:.0f}%: their negative and "
        f"banding printings sell for many times the plain one.",
    )
    return fig


def fig_breakeven(report: dict, theme: dict) -> plt.Figure:
    """The chance a pack holds at least what it cost, on both price tiers."""
    zeta, cheap = tiers(report)
    price = pack_price(report)
    at = round(price * 2) / 2

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.6))

    odds = {}
    for name, tier, colour in (
        ("Zeta prices", zeta, theme["ink"]),
        ("Cheapest-printing prices", cheap, theme["accent"]),
    ):
        survival = tier["distribution"]["survival"]
        xs = [p for p, _ in survival]
        ys = [s * 100 for _, s in survival]
        ax.fill_between(xs, ys, color=colour, alpha=0.08, linewidth=0)
        ax.plot(xs, ys, color=colour, linewidth=2, solid_joinstyle="round", label=name)
        odds[name] = dict(survival).get(at, 0) * 100
        ax.plot(
            [price],
            [odds[name]],
            marker="o",
            markersize=8,
            color=colour,
            markeredgecolor=theme["panel"],
            markeredgewidth=2,
            zorder=4,
        )
        ax.annotate(
            f"{odds[name]:.0f}%",
            xy=(price, odds[name]),
            xytext=(10, 6),
            textcoords="offset points",
            fontsize=10,
            color=colour,
        )

    ax.axvline(price, color=theme["ink_mute"], linewidth=1, zorder=2)
    ax.annotate(
        f"Pack price {money(price)}",
        xy=(price, 102),
        xytext=(6, 0),
        textcoords="offset points",
        va="top",
        fontsize=9,
        color=theme["ink_mute"],
    )

    xs = [p for p, _ in zeta["distribution"]["survival"]]
    ax.set_xlim(0, xs[-1])
    ax.set_ylim(0, 104)
    ax.set_xticks(range(0, int(xs[-1]) + 1, 20))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y")
    ax.set_xlabel("PACK VALUE AT LEAST", loc="left", labelpad=10)
    ax.legend(loc="upper right", labelcolor=theme["ink_dim"])
    frame(ax, theme)

    title_block(
        ax,
        theme,
        f"{odds['Zeta prices']:.0f}% of packs are worth more than they cost",
        f"Share of packs holding at least a given amount, against the {money(price)} pack. "
        f"{odds['Cheapest-printing prices']:.0f}% at cheapest-printing prices.",
    )
    zs = dict(zeta["distribution"]["survival"])
    footnote(
        fig,
        theme,
        f"At Zeta prices {zs.get(50.0, 0) * 100:.0f}% of packs clear $50 "
        f"and {zs.get(100.0, 0) * 100:.0f}% clear $100.",
    )
    return fig


def fig_pools(report: dict, theme: dict) -> plt.Figure:
    """Every card in the set, valued, on a log scale."""
    zeta, _ = tiers(report)

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.4))

    for row, rarity in enumerate(RARITY_ORDER):
        y = len(RARITY_ORDER) - 1 - row
        cards = [c for c in zeta["cards"] if c["rarity"] == rarity]
        stats = zeta["pools"][rarity]

        ax.axhline(y, color=theme["grid"], linewidth=0.8, zorder=1)

        # Same value, same x -- so the jitter is vertical only, and seeded off
        # the card's own index so a rebuild draws the identical plate.
        for i, card in enumerate(cards):
            offset = (((i * 2654435761) % 1000) / 1000 - 0.5) * 0.46
            ax.plot(
                [card["value"]],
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

    values = [c["value"] for c in zeta["cards"]]
    ax.set_xscale("log")
    ax.set_xlim(min(values) * 0.6, max(values) * 1.6)
    ax.set_ylim(-0.7, len(RARITY_ORDER) - 0.3)
    ax.set_yticks(range(len(RARITY_ORDER)))
    ax.set_yticklabels(
        [f"{r.title()}\nn = {zeta['pools'][r]['n']}" for r in reversed(RARITY_ORDER)],
        color=theme["ink"],
        fontsize=10,
    )
    ax.set_xticks([t for t in (0.1, 0.3, 1, 3, 10, 30, 100, 300) if min(values) * 0.6 <= t <= max(values) * 1.6])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:g}"))
    ax.minorticks_off()
    ax.grid(axis="x")
    ax.set_xlabel("AVERAGE VALUE OF ONE PULL, LOG SCALE", loc="left", labelpad=10)
    frame(ax, theme)

    handles = [
        plt.Line2D([], [], color=theme["ink"], linewidth=2, label="Median"),
        plt.Line2D([], [], color=theme["ink_dim"], linewidth=2, linestyle=(0, (2, 2)), label="Mean"),
    ]
    ax.legend(handles=handles, loc="lower right", labelcolor=theme["ink_dim"])

    title_block(
        ax,
        theme,
        f"All {report['set_size']} cards, by rarity",
        "What one pull of each card is worth, averaged over the treatment it might roll.",
    )
    footnote(
        fig,
        theme,
        f"Mythic median {money(zeta['pools']['mythic']['median'])} against a "
        f"{money(zeta['pools']['mythic']['mean'])} mean; the top card drags each pool right.",
    )
    return fig


def fig_top_cards(report: dict, theme: dict) -> plt.Figure:
    """Price times pull rate: the dollars each printing is personally worth."""
    zeta, _ = tiers(report)
    total = zeta["exact"]["total"]
    rows = zeta["rows"][:12]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 5.2))

    ys = list(range(len(rows)))[::-1]
    ax.barh(
        ys,
        [c["ev"] for c in rows],
        height=0.42,
        color=[theme["rarity"][c["rarity"]] for c in rows],
        linewidth=0,
    )

    for y, row in zip(ys, rows):
        ax.annotate(
            prose(f"{money(row['ev'])}   at {money(row['price'])}"),
            xy=(row["ev"], y),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=theme["ink_dim"],
        )

    ax.set_yticks(ys)
    ax.set_yticklabels([printing_label(c) for c in rows], color=theme["ink"], fontsize=10)
    ax.set_xlim(0, rows[0]["ev"] * 1.5)
    money_axis(ax)
    ax.grid(axis="x")
    ax.set_xlabel("EXPECTED DOLLARS PER PACK", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    shown = [r for r in RARITY_ORDER if any(c["rarity"] == r for c in rows)]
    rarity_legend(ax, theme, only=shown, loc="lower right", ncols=len(shown))

    conc = zeta["concentration"]
    title_block(
        ax,
        theme,
        f"{conc['rows_for_half']} of {len(zeta['rows'])} printings carry half the pack's value",
        "Price times the chance a pack contains that printing. The twelve biggest.",
    )
    footnote(
        fig,
        theme,
        f"{printing_label(rows[0])} alone is {conc['top_n_share']['1'] * 100:.0f}% of the "
        f"{money(total)}; the top ten are {conc['top_n_share']['10'] * 100:.0f}%. Gini {conc['gini']:.2f}.",
    )
    return fig


def fig_colour(report: dict, theme: dict) -> plt.Figure:
    """How the value splits by colour."""
    zeta, _ = tiers(report)
    total = zeta["exact"]["total"]
    rows = list(zeta["by_color"].items())

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.0))

    ys = list(range(len(rows)))[::-1]
    values = [c["ev"] for _, c in rows]

    # One series, one colour -- except the bar the chart is about.
    colours = [theme["accent"] if i == 0 else theme["ink"] for i in range(len(rows))]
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

    lead_name, lead = rows[0]
    # How many of the next colours, together, the leader still outweighs.
    beaten, running = 0, 0.0
    for _, cell in rows[1:]:
        if running + cell["ev"] >= lead["ev"]:
            break
        running += cell["ev"]
        beaten += 1
    title_block(
        ax,
        theme,
        f"{lead['cards']} {lead_name} cards carry {lead['ev'] / total * 100:.0f}% of the value",
        "Expected dollars per pack by colour, at Zeta prices.",
    )
    words = {2: "two", 3: "three", 4: "four", 5: "five"}
    footnote(
        fig,
        theme,
        f"More than the next {words.get(beaten, beaten)} colours put together." if beaten > 1 else
        "The largest single block of value in the set.",
    )
    return fig


def fig_liquidity(report: dict, theme: dict) -> plt.Figure:
    """What survives if the cheap printings are written off as bulk."""
    zeta, _ = tiers(report)
    total = zeta["exact"]["total"]
    floors = report["liquidity_floors"]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 3.8))

    labels, values, written_off = [], [], []
    for floor in floors:
        row = zeta["liquidity"][str(float(floor))]
        labels.append("Everything" if floor == 0 else f"Only over ${floor:.0f}")
        values.append(row["ev"])
        written_off.append(row["written_off"])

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
                f"−{dropped}",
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

    worst = zeta["liquidity"][str(float(floors[-1]))]
    title_block(
        ax,
        theme,
        f"{worst['ev'] / total * 100:.0f}% of the value survives losing everything under ${floors[-1]:.0f}",
        "Pack EV at Zeta prices, with every printing under the floor written off.",
    )
    ax.set_xlabel("FIGURE IN EACH BAR: PRINTINGS WRITTEN OFF", loc="left", labelpad=10)
    footnote(
        fig,
        theme,
        f"Throw away all {worst['written_off']} of {len(zeta['rows'])} printings worth under "
        f"${floors[-1]:.0f} and {money(worst['ev'])} of the {money(total)} is left.",
    )
    return fig


def fig_completion(report: dict, theme: dict) -> plt.Figure:
    """How many packs a full set actually takes."""
    zeta, cheap = tiers(report)
    cards = report["completion"]["cards"]
    price = pack_price(report)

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

    for y, value in zip(ys, values):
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
    ax.set_yticklabels([f"All {r}s" for r in RARITY_ORDER], color=theme["ink"], fontsize=10)
    ax.set_xlim(0, whole * 1.42)
    ax.grid(axis="x")
    ax.set_xlabel("PACKS OPENED, ON AVERAGE", loc="left", labelpad=10)
    frame(ax, theme, axis="y")

    title_block(
        ax,
        theme,
        "Collecting it by the pack is the expensive way",
        f"Expected packs to see every card at least once: {money0(whole * price)} at {money(price)} a pack.",
    )
    footnote(
        fig,
        theme,
        f"One of every card as singles: {money0(zeta['set_total'])} in standard Zeta printings, "
        f"{money0(cheap['set_total'])} as the cheapest legal copies.",
    )
    return fig


def fig_treatments(report: dict, theme: dict) -> plt.Figure:
    """What the negative and banding printings sell for, against the standard."""
    zeta, _ = tiers(report)
    prem = report["treatment_premium"]
    ratios = prem["median_ratio"]
    total = zeta["exact"]["total"]

    groups = ["all", *RARITY_ORDER]
    series = (
        ("negative", "Negative", theme["ink"]),
        ("banding", "Color banding", theme["accent"]),
    )

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 4.6))

    height = 0.32
    ys = list(range(len(groups)))[::-1]
    for offset, (key, label, colour) in zip((height / 2, -height / 2), series):
        for y, group in zip(ys, groups):
            cell = ratios[key].get(group)
            if not cell:
                continue
            ax.barh(y + offset, cell["median"], height=height * 0.9, color=colour, linewidth=0)
            note = f"{cell['median']:.1f}×" + (f"  (n = {cell['n']})" if cell["n"] < 10 else "")
            ax.annotate(
                note,
                xy=(cell["median"], y + offset),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                fontsize=9,
                color=theme["ink_dim"],
            )

    ax.axvline(1, color=theme["ink_mute"], linewidth=1, zorder=2)
    ax.annotate(
        "1× = the standard printing",
        xy=(1, len(groups) - 0.45),
        xytext=(6, 0),
        textcoords="offset points",
        va="center",
        fontsize=9,
        color=theme["ink_mute"],
    )

    ax.set_yticks(ys)
    ax.set_yticklabels(
        ["All cards" if g == "all" else f"{g.title()}s" for g in groups],
        color=theme["ink"],
        fontsize=10,
    )
    ax.set_ylim(-0.6, len(groups) - 0.2)
    top = max(c["median"] for s in ratios.values() for c in s.values())
    ax.set_xlim(0, top * 1.3)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 5, 10], integer=True))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}×"))
    ax.grid(axis="x")
    ax.set_xlabel("MEDIAN PRICE, AS A MULTIPLE OF THE STANDARD PRINTING", loc="left", labelpad=10)
    ax.legend(
        handles=[
            plt.Rectangle((0, 0), 1, 1, facecolor=colour, edgecolor="none", label=label)
            for _, label, colour in series
        ],
        loc="lower right",
        labelcolor=theme["ink_dim"],
        handlelength=1.1,
        handleheight=1.1,
    )
    frame(ax, theme, axis="y")

    ev = prem["ev_by_treatment"]
    rates = report["treatments"]
    rare_share = (rates["negative"]["rate"] + rates["banding"]["rate"]) * 100
    title_block(
        ax,
        theme,
        f"A negative sells for {ratios['negative']['all']['median']:.1f}× the plain card, "
        f"color banding {ratios['banding']['all']['median']:.1f}×",
        "Median over the cards with a Scryfall price for both printings.",
    )
    footnote(
        fig,
        theme,
        f"They are {rare_share:.0f}% of the cards pulled and "
        f"{money(ev['negative'] + ev['banding'])} of the {money(total)} a pack is worth; "
        f"the same pack all standard is {money(prem['ev_all_standard'])}.",
    )
    return fig


def fig_zeta_vs_cheapest(report: dict, theme: dict) -> plt.Figure:
    """Each card's standard Zeta printing against its cheapest copy elsewhere."""
    zvc = report["zeta_vs_cheapest"]
    rows = [r for r in zvc["cards"] if r["zeta"] and r["other"]]

    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, 5.6))

    lo = min(min(r["zeta"], r["other"]) for r in rows) * 0.7
    hi = max(max(r["zeta"], r["other"]) for r in rows) * 1.4

    # Below the diagonal the Zeta copy is the cheaper one.
    ax.fill_between([lo, hi], [lo, lo], [lo, hi], color=theme["ink"], alpha=0.05, linewidth=0)
    ax.plot([lo, hi], [lo, hi], color=theme["ink_mute"], linewidth=1, zorder=2)

    for rarity in RARITY_ORDER:
        pts = [r for r in rows if r["rarity"] == rarity]
        ax.scatter(
            [r["other"] for r in pts],
            [r["zeta"] for r in pts],
            s=34,
            color=theme["rarity"][rarity],
            edgecolors=theme["panel"],
            linewidths=1,
            zorder=3,
        )

    ax.annotate(
        f"Zeta copy cheaper: {zvc['zeta_cheaper']} cards",
        xy=(hi, lo),
        xytext=(-10, 10),
        textcoords="offset points",
        ha="right",
        va="bottom",
        fontsize=10,
        color=theme["ink_dim"],
    )
    ax.annotate(
        f"Zeta copy dearer: {zvc['compared'] - zvc['zeta_cheaper']} cards",
        xy=(lo, hi),
        xytext=(10, -10),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=10,
        color=theme["ink_dim"],
    )

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ticks = [t for t in (0.1, 0.3, 1, 3, 10, 30, 100, 300) if lo <= t <= hi]
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:g}"))
    ax.set_xticks(ticks)
    ax.set_yticks(ticks)
    ax.minorticks_off()
    ax.grid(True)
    ax.set_xlabel("CHEAPEST LEGAL PRINTING FROM ANY OTHER SET", loc="left", labelpad=10)
    ax.set_ylabel("STANDARD ZETA PRINTING", loc="bottom", labelpad=10)
    frame(ax, theme)
    ax.spines["left"].set_visible(True)
    ax.spines["left"].set_color(theme["rule"])

    rarity_legend(ax, theme, loc="center right")

    title_block(
        ax,
        theme,
        f"The Zeta printing is the cheapest copy of {zvc['zeta_cheaper']} of {zvc['compared']} cards",
        "Each card's plain Zeta printing against its cheapest tournament-legal copy elsewhere, log scales.",
    )
    footnote(
        fig,
        theme,
        f"The median Zeta printing costs {zvc['median_ratio']:.2f}× the cheapest other copy.",
    )
    return fig


FIGURES = {
    "pack-value-distribution": fig_distribution,
    "value-by-slot": fig_slots,
    "break-even-odds": fig_breakeven,
    "treatment-premium": fig_treatments,
    "zeta-vs-cheapest": fig_zeta_vs_cheapest,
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
