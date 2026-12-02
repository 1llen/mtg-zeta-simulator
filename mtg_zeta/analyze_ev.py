"""Expected value of a Zeta Booster, exactly and by simulation.

Run:  python -m mtg_zeta.analyze_ev [--packs N] [--seed N] [--out PATH]

Writes data/ev.json -- every number the report page draws -- and prints a
summary to the terminal.

Two things are computed, and they answer different questions:

    Exact     the mean, in closed form. A slot's contribution is its count
              times the rarity-weighted mean of the pools it can draw from,
              and the pack is the sum of its slots. The simulator's
              no-duplicates rule does not disturb this: rejection sampling
              leaves every card in a pool equally likely to land in a given
              slot, so the marginal stays uniform and linearity of expectation
              carries the rest. No sampling error, no seed.

    Simulated everything the mean cannot say -- the median, the tails, the
              chance a pack clears what you paid for it. Packs are dealt
              through the same procedure app.js uses, duplicate rejection
              included, so the distribution is the shipped simulator's.

Both run on two price tiers, the two the simulator shows:

    zeta      the exact Zeta printing pulled, so the treatment rolled matters.
              A printing Scryfall has no price for falls back to the card's
              cheapest legal printing.
    cheapest  the cheapest tournament-legal printing of the card, any set and
              finish -- the same whatever the treatment.

The exact mean stays exact with per-printing prices: the treatment roll is
independent of the card, so each card enters the pool means at its
treatment-weighted average price.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .config import CARDS_JSON, DATA_DIR, PACK_SIZE, PACK_SLOTS, RARITY_COUNTS, TREATMENTS

log = logging.getLogger(__name__)

EV_JSON = DATA_DIR / "ev.json"

RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

TIERS = ("zeta", "cheapest")
PRIMARY_TIER = "zeta"
TREATMENT_ORDER = tuple(TREATMENTS)

# Pack totals a buyer would actually ask about, in dollars.
THRESHOLDS = (5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200)

# A card has to be worth something before it is worth listing, packing and
# mailing. EV recomputed with everything under the floor written off as bulk.
LIQUIDITY_FLOORS = (0.0, 1.0, 2.0, 5.0, 10.0)

PERCENTILES = (1, 5, 10, 25, 50, 75, 90, 95, 99, 99.9)


# --- Loading -----------------------------------------------------------------


def load_db() -> dict[str, Any]:
    """cards.json, with the rarity split verified against the published counts."""
    db = json.loads(CARDS_JSON.read_text(encoding="utf-8"))

    counts = Counter(c["rarity"] for c in db["cards"])
    if counts != Counter(RARITY_COUNTS):
        raise SystemExit(f"rarity split {dict(counts)} != published {RARITY_COUNTS}")

    return db


def cheapest_price(card: dict) -> float:
    return (card.get("cheapest") or {}).get("price_usd") or 0.0


def is_fallback(card: dict, treatment: str) -> bool:
    """True when the Zeta tier has to borrow the cheapest price for a printing."""
    return card["printings"][treatment].get("price_usd") is None


def printing_price(card: dict, treatment: str, tier: str) -> float:
    """What one printing is worth on a tier."""
    if tier == "zeta" and not is_fallback(card, treatment):
        return card["printings"][treatment]["price_usd"]
    return cheapest_price(card)


def card_value(card: dict, tier: str) -> float:
    """One pull of the card, averaged over the treatment it might roll."""
    return sum(
        TREATMENTS[t]["rate"] * printing_price(card, t, tier) for t in TREATMENT_ORDER
    )


def pools(cards: list[dict], tier: str) -> dict[str, list[float]]:
    """Treatment-weighted card values per rarity pool, on one tier."""
    out: dict[str, list[float]] = defaultdict(list)
    for card in cards:
        out[card["rarity"]].append(card_value(card, tier))
    return dict(out)


# --- Exact expected value ----------------------------------------------------


def slot_ev(slot: dict, means: dict[str, float]) -> float:
    """One slot's expected contribution: count x rarity-weighted pool mean."""
    return slot["count"] * sum(p * means[r] for r, p in slot["odds"].items())


def per_card_rates() -> dict[str, float]:
    """Expected copies of one *named* card per pack, by its rarity.

    Summed over every slot that can produce the rarity, so the wildcard's
    contribution lands here alongside the slot dedicated to the rarity.
    """
    return {
        rarity: sum(s["count"] * s["odds"].get(rarity, 0.0) for s in PACK_SLOTS)
        / RARITY_COUNTS[rarity]
        for rarity in RARITY_ORDER
    }


def exact_ev(price_pools: dict[str, list[float]]) -> dict[str, Any]:
    """Closed-form pack EV, broken out by slot and by rarity."""
    means = {r: statistics.fmean(v) for r, v in price_pools.items()}

    slots = [
        {
            "name": slot["name"],
            "label": slot["label"],
            "count": slot["count"],
            "odds": slot["odds"],
            "ev": slot_ev(slot, means),
        }
        for slot in PACK_SLOTS
    ]

    # How much of the pack's EV each rarity supplies across every slot that can
    # produce it -- the rare slot and the wildcard both feed rare/mythic.
    by_rarity = {
        rarity: sum(
            s["count"] * s["odds"].get(rarity, 0.0) * means[rarity] for s in PACK_SLOTS
        )
        for rarity in RARITY_ORDER
    }

    return {
        "total": sum(s["ev"] for s in slots),
        "slots": slots,
        "by_rarity": by_rarity,
        "per_card_rate": per_card_rates(),
        "pool_means": means,
    }


def pool_stats(price_pools: dict[str, list[float]]) -> dict[str, Any]:
    """Median / mean / spread per rarity pool."""
    out = {}
    for rarity in RARITY_ORDER:
        prices = sorted(price_pools[rarity])
        out[rarity] = {
            "n": len(prices),
            "min": prices[0],
            "median": statistics.median(prices),
            "mean": statistics.fmean(prices),
            "max": prices[-1],
            "stdev": statistics.stdev(prices) if len(prices) > 1 else 0.0,
            "total": sum(prices),
        }
    return out


# --- Simulation --------------------------------------------------------------


def simulate(cards: list[dict], tier: str, packs: int, seed: int) -> dict[str, Any]:
    """Deal `packs` boosters the way app.js does and record what came out.

    Rarity is rolled per slot, the card is drawn uniformly from that pool, and
    a card already in the pack is redrawn -- the same procedure, so the
    distribution below is the one the shipped simulator shows. Each card is
    priced as the treatment it actually rolled.
    """
    rng = random.Random(seed)

    by_rarity: dict[str, list[int]] = defaultdict(list)
    for i, card in enumerate(cards):
        by_rarity[card["rarity"]].append(i)
    price = [
        {t: printing_price(card, t, tier) for t in TREATMENT_ORDER} for card in cards
    ]

    # Slots flattened to one draw each, with the rarity odds pre-split into the
    # parallel lists random.choices wants.
    draws = []
    for slot in PACK_SLOTS:
        rarities = list(slot["odds"])
        weights = [slot["odds"][r] for r in rarities]
        for _ in range(slot["count"]):
            draws.append((slot["name"], rarities, weights))

    treatments = list(TREATMENTS)
    treat_weights = [TREATMENTS[t]["rate"] for t in treatments]

    totals: list[float] = []
    best_cards: list[float] = []
    slot_totals: dict[str, float] = defaultdict(float)
    rarity_counts: Counter = Counter()
    treatment_counts: Counter = Counter()
    packs_with: Counter = Counter()

    choices, randrange = rng.choices, rng.randrange

    for _ in range(packs):
        seen: set[int] = set()
        total = best = 0.0
        n_rare_plus = n_nonstandard = 0

        for (slot_name, rarities, weights) in draws:
            rarity = choices(rarities, weights)[0]
            pool = by_rarity[rarity]

            idx = pool[randrange(len(pool))]
            while idx in seen:
                idx = pool[randrange(len(pool))]
            seen.add(idx)

            treatment = choices(treatments, treat_weights)[0]
            treatment_counts[treatment] += 1

            value = price[idx][treatment]
            total += value
            best = max(best, value)
            slot_totals[slot_name] += value
            rarity_counts[rarity] += 1

            if rarity in ("rare", "mythic"):
                n_rare_plus += 1
            if treatment != "standard":
                n_nonstandard += 1

        totals.append(total)
        best_cards.append(best)
        if n_rare_plus >= 2:
            packs_with["two_rare_plus"] += 1
        if n_nonstandard:
            packs_with["nonstandard"] += 1
        if n_nonstandard >= 2:
            packs_with["two_nonstandard"] += 1

    totals.sort()
    best_cards.sort()

    return {
        "packs": packs,
        "seed": seed,
        "totals": totals,
        "best_cards": best_cards,
        "slot_means": {k: v / packs for k, v in slot_totals.items()},
        "rarity_rates": {k: v / packs for k, v in rarity_counts.items()},
        "treatment_rates": {
            k: v / (packs * PACK_SIZE) for k, v in treatment_counts.items()
        },
        "packs_with": {k: v / packs for k, v in packs_with.items()},
    }


def quantile(sorted_values: list[float], pct: float) -> float:
    """Percentile by nearest rank, on an already sorted list."""
    if not sorted_values:
        return 0.0
    i = min(len(sorted_values) - 1, max(0, round(pct / 100 * len(sorted_values)) - 1))
    return sorted_values[i]


def histogram(values: list[float], width: float, cap: float) -> dict[str, Any]:
    """Fixed-width bins up to `cap`, with everything above it in one tail bin."""
    n_bins = int(cap / width)
    counts = [0] * (n_bins + 1)
    for v in values:
        counts[min(n_bins, int(v / width))] += 1
    return {"width": width, "cap": cap, "counts": counts, "total": len(values)}


def distribution(sim: dict[str, Any], exact_total: float) -> dict[str, Any]:
    """Percentiles, threshold odds and a histogram of the simulated packs."""
    totals = sim["totals"]
    n = len(totals)

    return {
        "mean": statistics.fmean(totals),
        "stdev": statistics.stdev(totals),
        "percentiles": {str(p): quantile(totals, p) for p in PERCENTILES},
        "min": totals[0],
        "max": totals[-1],
        # The mean sits high on a distribution this skewed; how high is the
        # single most useful number on the page.
        "share_below_mean": sum(1 for v in totals if v < exact_total) / n,
        "at_least": {str(t): sum(1 for v in totals if v >= t) / n for t in THRESHOLDS},
        # P(pack clears its price) across a sweep, for the break-even curve.
        "survival": [
            [p / 2, sum(1 for v in totals if v >= p / 2) / n] for p in range(0, 241)
        ],
        "best_card_percentiles": {
            str(p): quantile(sim["best_cards"], p) for p in PERCENTILES
        },
        "histogram": histogram(totals, width=2.5, cap=150.0),
    }


# --- Derived readings --------------------------------------------------------


def printing_contributions(
    cards: list[dict], tier: str, rates: dict[str, float]
) -> list[dict[str, Any]]:
    """Every printing's expected dollars per pack: pull rate x price.

    On the zeta tier the negative Chrome Mox and the standard one are different
    cards with different prices, so this is per printing -- 363 rows. On the
    cheapest tier every treatment of a card has the same price, so it is one
    row per card, with treatment None.
    """
    if tier == "cheapest":
        rows = [
            {
                "name": card["name"],
                "treatment": None,
                "rarity": card["rarity"],
                "color": card["color_name"],
                "price": cheapest_price(card),
                "fallback": False,
                "rate": rates[card["rarity"]],
                "ev": rates[card["rarity"]] * cheapest_price(card),
            }
            for card in cards
        ]
        rows.sort(key=lambda r: r["ev"], reverse=True)
        return rows

    rows = []
    for card in cards:
        for t in TREATMENT_ORDER:
            rate = rates[card["rarity"]] * TREATMENTS[t]["rate"]
            price = printing_price(card, t, tier)
            rows.append(
                {
                    "name": card["name"],
                    "treatment": t,
                    "collector_number": card["printings"][t]["collector_number"],
                    "rarity": card["rarity"],
                    "color": card["color_name"],
                    "price": price,
                    "fallback": tier == "zeta" and is_fallback(card, t),
                    "rate": rate,
                    "ev": rate * price,
                }
            )
    rows.sort(key=lambda r: r["ev"], reverse=True)
    return rows


def concentration(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Lorenz curve and Gini over expected contribution, plus top-n shares."""
    evs = sorted(r["ev"] for r in rows)
    total = sum(evs)
    n = len(evs)

    cumulative, running = [], 0.0
    for v in evs:
        running += v
        cumulative.append(running / total)

    # Gini straight off the ordered values.
    gini = 2 * sum((i + 1) * v for i, v in enumerate(evs)) / (n * total) - (n + 1) / n

    return {
        "gini": gini,
        "lorenz": cumulative,
        "top_n_share": {
            str(k): sum(r["ev"] for r in rows[:k]) / total
            for k in (1, 3, 5, 10, 20, 30)
        },
        "rows_for_half": next(
            i + 1
            for i in range(n)
            if sum(r["ev"] for r in rows[: i + 1]) >= total / 2
        ),
    }


def liquidity_ev(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Pack EV recomputed with rows under each floor written off as bulk.

    Summing pull rate x price over printings is the same exact mean as the
    slot arithmetic, so the floor can be applied printing by printing.
    """
    return {
        str(floor): {
            "ev": sum(r["ev"] for r in rows if r["price"] >= floor),
            "written_off": sum(1 for r in rows if r["price"] < floor),
        }
        for floor in LIQUIDITY_FLOORS
    }


def by_color(cards: list[dict], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Expected dollars per pack contributed by each colour."""
    ev: Counter = Counter()
    for r in rows:
        ev[r["color"]] += r["ev"]
    counts = Counter(card["color_name"] for card in cards)
    return {
        c: {"ev": ev[c], "cards": counts[c], "ev_per_card": ev[c] / counts[c]}
        for c in sorted(ev, key=lambda k: -ev[k])
    }


# --- What the new prices show ------------------------------------------------


def treatment_premium(cards: list[dict], rates: dict[str, float]) -> dict[str, Any]:
    """What the negative and banding printings sell for against the standard.

    Ratios use only cards with a real Zeta price on both printings; nothing
    borrowed from the cheapest tier. The EV split is on the zeta tier.
    """
    ratios: dict[str, dict[str, list[float]]] = {
        t: defaultdict(list) for t in TREATMENT_ORDER if t != "standard"
    }
    for card in cards:
        std = card["printings"]["standard"].get("price_usd")
        if not std:
            continue
        for t in ratios:
            price = card["printings"][t].get("price_usd")
            if price is not None:
                ratios[t][card["rarity"]].append(price / std)
                ratios[t]["all"].append(price / std)

    ev_by_treatment = {
        t: sum(
            rates[c["rarity"]] * TREATMENTS[t]["rate"] * printing_price(c, t, "zeta")
            for c in cards
        )
        for t in TREATMENT_ORDER
    }
    # The same pack if every card came out as the plain photocopy.
    all_standard = sum(
        rates[c["rarity"]] * printing_price(c, "standard", "zeta") for c in cards
    )

    return {
        "median_ratio": {
            t: {
                group: {"median": statistics.median(v), "n": len(v)}
                for group, v in by_group.items()
            }
            for t, by_group in ratios.items()
        },
        "ev_by_treatment": ev_by_treatment,
        "ev_all_standard": all_standard,
    }


def zeta_vs_cheapest(cards: list[dict]) -> dict[str, Any]:
    """Each card's standard Zeta printing against its cheapest non-Zeta copy."""
    rows = []
    for card in cards:
        zeta = card["printings"]["standard"].get("price_usd")
        other = (card.get("cheapest_other") or {}).get("price_usd")
        rows.append(
            {
                "name": card["name"],
                "rarity": card["rarity"],
                "zeta": zeta,
                "other": other,
                "zeta_is_cheapest": bool((card.get("cheapest") or {}).get("zeta")),
            }
        )
    both = [r for r in rows if r["zeta"] and r["other"]]
    return {
        "cards": rows,
        "compared": len(both),
        "zeta_cheaper": sum(1 for r in both if r["zeta"] < r["other"]),
        "median_ratio": statistics.median(r["zeta"] / r["other"] for r in both),
        "zeta_is_cheapest": sum(1 for r in rows if r["zeta_is_cheapest"]),
    }


def fallbacks(cards: list[dict], rates: dict[str, float]) -> dict[str, Any]:
    """The printings with no Scryfall price, and how much the stand-in adds."""
    rows = [
        {
            "name": c["name"],
            "treatment": t,
            "collector_number": c["printings"][t]["collector_number"],
            "stand_in": cheapest_price(c),
            "ev": rates[c["rarity"]] * TREATMENTS[t]["rate"] * cheapest_price(c),
        }
        for c in cards
        for t in TREATMENT_ORDER
        if is_fallback(c, t)
    ]
    return {"printings": rows, "ev": sum(r["ev"] for r in rows)}


def _collector_wait(streams: list[tuple[float, int]]) -> float:
    """E[packs] until every stream has delivered at least once.

    Each named printing arrives as its own Poisson stream, and the wait for
    the last of them is

        E[T] = integral of 1 - prod(1 - exp(-rate_i * t)) dt

    `streams` groups them as (rate, how many printings share that rate).
    Poissonising the pack count is an approximation -- real pack counts are
    fixed, and a pack never repeats a card inside itself, which helps a
    little -- but it lands within a couple of percent of simulating it.
    """
    slowest = min(rate for rate, _ in streams)
    # Integrate out to where even the slowest stream is long done. The step is
    # fine enough that trapezoid error sits far below the Poisson error.
    limit, step = 40 / slowest, 0.25

    total, t, previous = 0.0, 0.0, 1.0  # previous = P(incomplete) at t = 0
    while t < limit:
        t += step
        survive = 1.0
        for rate, n in streams:
            survive *= (1 - math.exp(-rate * t)) ** n
        current = 1 - survive
        total += (previous + current) / 2 * step
        previous = current
    return total


def completion(include_treatments: bool) -> dict[str, Any]:
    """Expected packs to collect one of everything, whole set and per rarity.

    With `include_treatments`, each of the three photocopy treatments counts
    as its own collectible -- 363 printings rather than 121 cards.
    """
    rates = per_card_rates()
    treatment_rates = (
        [t["rate"] for t in TREATMENTS.values()] if include_treatments else [1.0]
    )

    per_rarity_streams = {
        rarity: [(rate * tr, RARITY_COUNTS[rarity]) for tr in treatment_rates]
        for rarity, rate in rates.items()
    }
    everything = [s for streams in per_rarity_streams.values() for s in streams]

    return {
        "expected_packs": _collector_wait(everything),
        "per_rarity": {
            rarity: _collector_wait(streams)
            for rarity, streams in per_rarity_streams.items()
        },
        "printings": sum(n for _, n in everything),
    }


def pack_odds() -> dict[str, float]:
    """Per-pack probabilities that fall straight out of the published rates."""
    rare_slot = PACK_SLOTS[2]["odds"]
    wild = PACK_SLOTS[3]["odds"]
    standard = TREATMENTS["standard"]["rate"]

    return {
        # The rarity rolls are independent, so this is exact.
        "mythic": 1 - (1 - rare_slot["mythic"]) * (1 - wild["mythic"]),
        "two_rare_plus": wild["rare"] + wild["mythic"],
        "two_mythic": rare_slot["mythic"] * wild["mythic"],
        "any_nonstandard": 1 - standard**PACK_SIZE,
        "all_standard": standard**PACK_SIZE,
        "named_mythic": per_card_rates()["mythic"],
        "named_rare": per_card_rates()["rare"],
        "named_common": per_card_rates()["common"],
    }


# --- Reporting ---------------------------------------------------------------


def money(v: float) -> str:
    return f"${v:,.2f}"


def summarise(report: dict[str, Any]) -> str:
    """The terminal write-up."""
    tier = report["tiers"][report["primary_tier"]]
    cheap = report["tiers"]["cheapest"]
    exact, dist = tier["exact"], tier["distribution"]
    prem = report["treatment_premium"]
    lines = [
        f"{report['set_name']}",
        f"{report['packs']:,} packs simulated, seed {report['seed']}, "
        f"Scryfall prices of {report['prices_updated_at'][:10]}",
        "",
        f"  Expected value   {money(exact['total'])} per pack at Zeta prices (exact)",
        f"                   {money(cheap['exact']['total'])} at cheapest-printing prices",
        f"                   {money(prem['ev_all_standard'])} if every card were standard",
        f"                   {money(report['fallbacks']['ev'])} of it from "
        f"{len(report['fallbacks']['printings'])} unpriced printings at their cheapest",
        f"  Median pack      {money(dist['percentiles']['50'])}",
        f"  Below the mean   {dist['share_below_mean']:.1%} of packs",
        f"  Middle half      {money(dist['percentiles']['25'])}"
        f" to {money(dist['percentiles']['75'])}",
        f"  Top 1%           {money(dist['percentiles']['99'])} and up"
        f"  (best seen {money(dist['max'])})",
        "",
        "  Slot                       EV     share",
    ]

    for slot in exact["slots"]:
        label = f"{slot['count']}x {slot['label']}"
        share = slot["ev"] / exact["total"]
        lines.append(f"  {label:<22} {money(slot['ev']):>8}  {share:>6.1%}")

    lines += ["", "  Rarity     n    median      mean        max     pull/pack"]
    for rarity in RARITY_ORDER:
        s = tier["pools"][rarity]
        rate = exact["per_card_rate"][rarity]
        lines.append(
            f"  {rarity:<9} {s['n']:>2}  {money(s['median']):>8}  "
            f"{money(s['mean']):>8}  {money(s['max']):>9}   {rate:>7.2%}"
        )

    lines += ["", "  P(pack is worth at least)"]
    for t in (10, 20, 30, 50, 100):
        lines.append(f"    {money(t):>8}  {dist['at_least'][str(t)]:>7.2%}")

    lines += ["", "  Treatment premium, median multiple of the standard printing"]
    for t, groups in prem["median_ratio"].items():
        cells = "  ".join(
            f"{g} {groups[g]['median']:.1f}x" for g in ("all", *RARITY_ORDER) if g in groups
        )
        lines.append(f"    {t:<9} {cells}")

    zvc = report["zeta_vs_cheapest"]
    lines += [
        "",
        f"  Standard Zeta printing cheaper than any other printing: "
        f"{zvc['zeta_cheaper']}/{zvc['compared']} cards "
        f"(median {zvc['median_ratio']:.2f}x the cheapest other)",
    ]

    top = tier["rows"][:5]
    lines += ["", "  Biggest EV contributors"]
    for row in top:
        label = f"{row['name']} ({row['treatment']})"
        lines.append(
            f"    {label:<34} {money(row['price']):>8}"
            f"  ->{money(row['ev']):>7} /pack  ({row['ev'] / exact['total']:.1%})"
        )

    return "\n".join(lines)


def build_report(db: dict[str, Any], packs: int, seed: int) -> dict[str, Any]:
    cards = db["cards"]
    rates = per_card_rates()
    tiers = {}

    for tier in TIERS:
        price_pools = pools(cards, tier)
        exact = exact_ev(price_pools)
        log.info("simulating %s packs on the %s tier...", f"{packs:,}", tier)
        sim = simulate(cards, tier, packs, seed)
        rows = printing_contributions(cards, tier, rates)

        tiers[tier] = {
            "exact": exact,
            "pools": pool_stats(price_pools),
            "distribution": distribution(sim, exact["total"]),
            "simulated": {
                "slot_means": sim["slot_means"],
                "rarity_rates": sim["rarity_rates"],
                "treatment_rates": sim["treatment_rates"],
                "packs_with": sim["packs_with"],
            },
            # Per printing on zeta, per card on cheapest; see printing_contributions.
            "rows": rows,
            # One pull of each card, averaged over its treatments.
            "cards": [
                {"name": c["name"], "rarity": c["rarity"], "value": card_value(c, tier)}
                for c in cards
            ],
            "concentration": concentration(rows),
            "liquidity": liquidity_ev(rows),
            "by_color": by_color(cards, rows),
            # One of every card bought as singles: the standard printing on
            # the zeta tier, the cheapest copy on the cheapest tier.
            "set_total": sum(printing_price(c, "standard", tier) for c in cards),
            # One of every printing, all three treatments.
            "printings_total": sum(r["price"] for r in rows),
        }

    return {
        "set_name": db["set_name"],
        "set_code": db["set_code"],
        "set_size": db["set_size"],
        "generated_at": db["generated_at"],
        "prices_updated_at": db["prices_updated_at"],
        "packs": packs,
        "seed": seed,
        "primary_tier": PRIMARY_TIER,
        "pack": db["pack"],
        "treatments": db["treatments"],
        "price_source": db["price_source"],
        "treatment_premium": treatment_premium(cards, rates),
        "zeta_vs_cheapest": zeta_vs_cheapest(cards),
        "fallbacks": fallbacks(cards, rates),
        "odds": pack_odds(),
        "completion": {
            "cards": completion(include_treatments=False),
            "printings": completion(include_treatments=True),
        },
        "thresholds": list(THRESHOLDS),
        "percentile_points": list(PERCENTILES),
        "liquidity_floors": list(LIQUIDITY_FLOORS),
        "tiers": tiers,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs", type=int, default=500_000)
    parser.add_argument("--seed", type=int, default=20260902)
    parser.add_argument("--out", type=Path, default=EV_JSON)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    if not CARDS_JSON.exists():
        raise SystemExit(
            f"{CARDS_JSON} not found -- run 'python -m mtg_zeta.build_database' first."
        )

    report = build_report(load_db(), args.packs, args.seed)
    print(summarise(report))

    out = args.out
    out.write_text(json.dumps(report, separators=(",", ":")), encoding="utf-8")
    log.info("wrote %s (%.0f KB)", out, out.stat().st_size / 1024)


if __name__ == "__main__":
    main()
