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
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import random
import statistics
from collections import Counter, defaultdict
from typing import Any

from .config import CARDS_JSON, DATA_DIR, PACK_SIZE, PACK_SLOTS, RARITY_COUNTS, TREATMENTS

log = logging.getLogger(__name__)

EV_JSON = DATA_DIR / "ev.json"

RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

# Both USD tiers build_database records. "market" is what the simulator totals;
# "low" is the cheapest single listing, carried through as the bear case.
PRICE_TIERS = {"market": "price_usd_market", "low": "price_usd"}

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


def pools(cards: list[dict], field: str) -> dict[str, list[float]]:
    """Prices per rarity pool, on one price tier. A missing price reads as 0."""
    out: dict[str, list[float]] = defaultdict(list)
    for card in cards:
        out[card["rarity"]].append(card.get(field) or 0.0)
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


def simulate(cards: list[dict], field: str, packs: int, seed: int) -> dict[str, Any]:
    """Deal `packs` boosters the way app.js does and record what came out.

    Rarity is rolled per slot, the card is drawn uniformly from that pool, and
    a card already in the pack is redrawn -- the same procedure, so the
    distribution below is the one the shipped simulator shows.
    """
    rng = random.Random(seed)

    by_rarity: dict[str, list[int]] = defaultdict(list)
    for i, card in enumerate(cards):
        by_rarity[card["rarity"]].append(i)
    price = [card.get(field) or 0.0 for card in cards]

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

            value = price[idx]
            total += value
            best = max(best, value)
            slot_totals[slot_name] += value
            rarity_counts[rarity] += 1

            treatment = choices(treatments, treat_weights)[0]
            treatment_counts[treatment] += 1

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


def card_contributions(
    cards: list[dict], field: str, rates: dict[str, float]
) -> list[dict[str, Any]]:
    """Every card's expected dollars per pack: pull rate x price."""
    rows = [
        {
            "name": card["name"],
            "rarity": card["rarity"],
            "color": card["color_name"],
            "price": card.get(field) or 0.0,
            "rate": rates[card["rarity"]],
            "ev": rates[card["rarity"]] * (card.get(field) or 0.0),
        }
        for card in cards
    ]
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
        "cards_for_half": next(
            i + 1
            for i in range(n)
            if sum(r["ev"] for r in rows[: i + 1]) >= total / 2
        ),
    }


def liquidity_ev(price_pools: dict[str, list[float]]) -> dict[str, Any]:
    """Pack EV recomputed with cards under each floor written off as bulk."""
    out = {}
    for floor in LIQUIDITY_FLOORS:
        floored = {
            r: [p if p >= floor else 0.0 for p in prices]
            for r, prices in price_pools.items()
        }
        means = {r: statistics.fmean(v) for r, v in floored.items()}
        out[str(floor)] = {
            "ev": sum(slot_ev(slot, means) for slot in PACK_SLOTS),
            "cards_written_off": sum(
                1 for prices in price_pools.values() for p in prices if p < floor
            ),
        }
    return out


def by_color(cards: list[dict], field: str, rates: dict[str, float]) -> dict[str, Any]:
    """Expected dollars per pack contributed by each colour."""
    ev: Counter = Counter()
    counts: Counter = Counter()
    for card in cards:
        ev[card["color_name"]] += rates[card["rarity"]] * (card.get(field) or 0.0)
        counts[card["color_name"]] += 1
    return {
        c: {"ev": ev[c], "cards": counts[c], "ev_per_card": ev[c] / counts[c]}
        for c in sorted(ev, key=lambda k: -ev[k])
    }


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
    exact, dist = tier["exact"], tier["distribution"]
    lines = [
        f"{report['set_name']}",
        f"{report['packs']:,} packs simulated, seed {report['seed']}, market prices",
        "",
        f"  Expected value   {money(exact['total'])} per pack (exact)",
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

    top = tier["cards"][:5]
    lines += ["", "  Biggest EV contributors"]
    for row in top:
        lines.append(
            f"    {row['name']:<24} {money(row['price']):>8}"
            f"  ->{money(row['ev']):>7} /pack  ({row['ev'] / exact['total']:.1%})"
        )

    return "\n".join(lines)


def build_report(db: dict[str, Any], packs: int, seed: int) -> dict[str, Any]:
    cards = db["cards"]
    rates = per_card_rates()
    tiers = {}

    for tier, field in PRICE_TIERS.items():
        price_pools = pools(cards, field)
        exact = exact_ev(price_pools)
        log.info("simulating %s packs on the %s tier...", f"{packs:,}", tier)
        sim = simulate(cards, field, packs, seed)
        rows = card_contributions(cards, field, rates)

        tiers[tier] = {
            "field": field,
            "exact": exact,
            "pools": pool_stats(price_pools),
            "distribution": distribution(sim, exact["total"]),
            "simulated": {
                "slot_means": sim["slot_means"],
                "rarity_rates": sim["rarity_rates"],
                "treatment_rates": sim["treatment_rates"],
                "packs_with": sim["packs_with"],
            },
            "cards": rows,
            "concentration": concentration(rows),
            "liquidity": liquidity_ev(price_pools),
            "by_color": by_color(cards, field, rates),
            "set_total": sum(sum(v) for v in price_pools.values()),
        }

    return {
        "set_name": db["set_name"],
        "set_code": db["set_code"],
        "set_size": db["set_size"],
        "generated_at": db["generated_at"],
        "packs": packs,
        "seed": seed,
        "primary_tier": "market",
        "pack": db["pack"],
        "treatments": db["treatments"],
        "price_notes": db["price_notes"],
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
    parser.add_argument("--out", default=EV_JSON)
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
