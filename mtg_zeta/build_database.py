"""Join Scryfall, manavalue and draftsim into data/cards.json.

Scryfall is authoritative for card identity, the three print treatments and
prices (see update_prices); manavalue supplies the older all-printings price
tiers; draftsim is kept as an independent cross-check on the rarities. Each of
the 121 cards ends up with a `printings` map holding its standard, negative and
banding versions.

Run:  python -m mtg_zeta.build_database [--refresh]
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from .config import (
    CARDS_JSON,
    DATABASE_IMAGE_SIZES,
    DEFAULT_IMAGE_SIZE,
    IMAGE_SOURCES,
    PACK_SIZE,
    PACK_SLOTS,
    RARITY_COUNTS,
    REMOTE_IMAGE_SIZE,
    SET_NAME,
    SET_SIZE,
    TOTAL_PRINTINGS,
    TREATMENT_ORDER,
    TREATMENTS,
    treatment_for_collector_number,
)
from .fetch import fetch_draftsim, fetch_manavalue
from .parsers import parse_draftsim, parse_manavalue
from .scryfall import fetch_prints
from .update_prices import apply_prices, check, write_database

log = logging.getLogger(__name__)


def image_url_for(print_obj: dict[str, Any], size: str = DEFAULT_IMAGE_SIZE) -> str:
    """Pick an image rendering from a Scryfall print, ignoring its cache-buster."""
    uris = print_obj.get("image_uris") or {}
    url = uris.get(size) or uris.get("normal") or ""
    return url.split("?", 1)[0]


def image_urls_for(print_obj: dict[str, Any]) -> dict[str, str]:
    """Every rendering the hosted build might link to, keyed by Scryfall size.

    Carrying these means the page can run with no images/ tree at all -- the
    browser pulls art straight from Scryfall's CDN. The cache-buster query is
    dropped so the URLs stay stable between database rebuilds.
    """
    urls = {}
    for size in DATABASE_IMAGE_SIZES:
        url = image_url_for(print_obj, size)
        if url:
            urls[size] = url
    missing = [s for s in DATABASE_IMAGE_SIZES if s not in urls]
    if missing:
        raise ValueError(
            f"{print_obj.get('name')} #{print_obj.get('collector_number')}: "
            f"Scryfall has no {', '.join(missing)} rendering"
        )
    return urls


def _price(prices: dict[str, Any], vendor: str, scope: str, tier: str, finish: str):
    """Safely dig into the nested manavalue price object."""
    try:
        return prices[vendor][scope][tier][finish]
    except (KeyError, TypeError):
        return None


def _color_bucket(colors: list[str]) -> tuple[str, str]:
    """Collapse Scryfall's colour array into a single bucket, as draftsim groups them."""
    if not colors:
        return "c", "colorless"
    if len(colors) > 1:
        return "m", "multicolor"
    letter = colors[0].lower()
    return letter, {
        "w": "white", "u": "blue", "b": "black", "r": "red", "g": "green",
    }.get(letter, "unknown")


def build() -> dict[str, Any]:
    prints = fetch_prints()
    manavalue = parse_manavalue(fetch_manavalue())
    draftsim = parse_draftsim(fetch_draftsim())

    log.info(
        "parsed %d Scryfall prints, %d manavalue cards, %d draftsim cards",
        len(prints), len(manavalue), len(draftsim),
    )

    if len(prints) != TOTAL_PRINTINGS:
        raise ValueError(f"expected {TOTAL_PRINTINGS} SLZ prints, got {len(prints)}")

    # Group the three treatments of each card by oracle_id -- stable across
    # printings, unlike the per-print Scryfall id.
    by_oracle: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in prints:
        by_oracle[p["oracle_id"]].append(p)

    if len(by_oracle) != SET_SIZE:
        raise ValueError(f"expected {SET_SIZE} distinct cards, got {len(by_oracle)}")

    prices_by_name = {c.name: c.prices for c in manavalue}
    rarity_by_name = {c.name: c.rarity for c in draftsim}

    cards: list[dict[str, Any]] = []
    for oracle_id, group in by_oracle.items():
        group.sort(key=lambda p: int(p["collector_number"]))
        base = group[0]
        name = base["name"]

        printings: dict[str, Any] = {}
        for p in group:
            number = int(p["collector_number"])
            treatment = treatment_for_collector_number(number)
            if treatment in printings:
                raise ValueError(f"{name}: two prints map to treatment {treatment!r}")
            printings[treatment] = {
                "scryfall_id": p["id"],
                "collector_number": number,
                # As printed on the card face, e.g. "U 0155".
                "collector_number_printed": f"{number:04d}",
                # Kept as the single canonical link (the full-size PNG, what
                # download_images pulls); image_urls carries the rest.
                "image_url": image_url_for(p),
                "image_urls": image_urls_for(p),
                "image_file": f"{p['id']}.png",
                "scryfall_uri": p.get("scryfall_uri", ""),
            }

        missing = [t for t in TREATMENT_ORDER if t not in printings]
        if missing:
            raise ValueError(f"{name}: missing treatments {missing}")

        rarities = {p["rarity"] for p in group}
        if len(rarities) != 1:
            raise ValueError(f"{name}: inconsistent rarity across prints: {rarities}")
        rarity = rarities.pop()

        if name in rarity_by_name and rarity_by_name[name] != rarity:
            log.warning(
                "rarity disagreement for %s: scryfall=%s draftsim=%s",
                name, rarity, rarity_by_name[name],
            )

        prices = prices_by_name.get(name)
        if prices is None:
            log.warning("no manavalue price record for %s", name)
            prices = {}

        color, color_name = _color_bucket(base.get("colors") or [])

        cards.append(
            {
                "oracle_id": oracle_id,
                "name": name,
                "rarity": rarity,
                "color": color,
                "color_name": color_name,
                "colors": base.get("colors") or [],
                "type_line": base.get("type_line", ""),
                "mana_cost": base.get("mana_cost", ""),
                "cmc": base.get("cmc"),
                "artist": base.get("artist", ""),
                # The cheapest listed non-foil copy of this card in ANY printing
                # -- what it would actually cost to acquire the card. The Zeta
                # Set is non-foil only, so the non-foil tier is the comparable.
                "price_usd": _price(prices, "tcg", "any", "low", "nonFoil"),
                "price_usd_market": _price(prices, "tcg", "any", "market", "nonFoil"),
                "price_usd_foil": _price(prices, "tcg", "any", "low", "foil"),
                "price_eur": _price(prices, "cm", "any", "low", "nonFoil"),
                "price_eur_market": _price(prices, "cm", "any", "market", "nonFoil"),
                "printings": {t: printings[t] for t in TREATMENT_ORDER},
            }
        )

    cards.sort(key=lambda c: c["printings"]["standard"]["collector_number"])
    _validate(cards)

    return {
        "set_name": SET_NAME,
        "set_code": "slz",
        "set_size": len(cards),
        "total_printings": sum(len(c["printings"]) for c in cards),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pack": {"size": PACK_SIZE, "slots": PACK_SLOTS},
        # How the page may resolve card art. "local" reads images/<treatment>/
        # <image_file>; "scryfall" reads printings[t].image_urls[remote_size].
        "images": {
            "sources": list(IMAGE_SOURCES),
            "remote_size": REMOTE_IMAGE_SIZE,
            "sizes": list(DATABASE_IMAGE_SIZES),
        },
        "treatments": TREATMENTS,
        "price_notes": (
            "price_usd_market is what non-foil copies trade at (TCGplayer "
            "market, all printings) and is the tier the simulator totals. "
            "price_usd is the cheapest single listing (TCGplayer low), i.e. "
            "what it costs to acquire the card, which runs well under market "
            "on anything thinly traded. Zeta-specific prices do not exist "
            "yet, and the three photocopy treatments have no separate market."
        ),
        "cards": cards,
    }


def _validate(cards: list[dict[str, Any]]) -> None:
    """Fail loudly if the scraped set no longer matches the published set."""
    if len(cards) != SET_SIZE:
        raise ValueError(f"expected {SET_SIZE} cards, got {len(cards)}")

    counts = Counter(c["rarity"] for c in cards)
    if counts != Counter(RARITY_COUNTS):
        raise ValueError(f"rarity counts {dict(counts)} != published {RARITY_COUNTS}")

    names = Counter(c["name"] for c in cards)
    dupes = [n for n, k in names.items() if k > 1]
    if dupes:
        raise ValueError(f"duplicate card names: {dupes}")

    # Every collector number 1..363 should be claimed exactly once.
    numbers = sorted(
        p["collector_number"] for c in cards for p in c["printings"].values()
    )
    if numbers != list(range(1, TOTAL_PRINTINGS + 1)):
        raise ValueError("collector numbers do not cover 1..%d exactly" % TOTAL_PRINTINGS)

    ids = [p["scryfall_id"] for c in cards for p in c["printings"].values()]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate Scryfall print ids")

    rates = sum(t["rate"] for t in TREATMENTS.values())
    if abs(rates - 1.0) > 1e-9:
        raise ValueError(f"treatment rates sum to {rates}, not 1.0")

    unpriced = [c["name"] for c in cards if c["price_usd"] is None]
    if unpriced:
        # Not fatal: a card can genuinely have no listings. Surface it instead.
        log.warning("%d cards have no cheapest non-foil price: %s", len(unpriced), unpriced)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the Zeta Set card database.")
    parser.add_argument(
        "--refresh", action="store_true", help="re-download every source"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    if args.refresh:
        fetch_prints(refresh=True)
        fetch_draftsim(refresh=True)
        fetch_manavalue(refresh=True)

    database = build()
    apply_prices(database)
    check(database)
    write_database(database)

    cards = database["cards"]
    priced = [c["price_usd"] for c in cards if c["price_usd"] is not None]
    log.info(
        "wrote %s (%d cards, %d printings)",
        CARDS_JSON, len(cards), database["total_printings"],
    )
    log.info(
        "priced %d/%d  min $%.2f  max $%.2f  mean $%.2f",
        len(priced), len(cards), min(priced), max(priced), sum(priced) / len(priced),
    )


if __name__ == "__main__":
    main()
