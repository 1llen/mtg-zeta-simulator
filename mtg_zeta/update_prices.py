"""Refresh the Scryfall prices in data/cards.json.

Two prices per pull:

  exact     printings.<treatment>.price_usd -- that exact Zeta printing, or
            null when Scryfall has no price for it yet.
  cheapest  card.cheapest -- the lowest price, any finish, across every
            tournament-legal paper printing of the card, Zeta's own included.
            card.cheapest_other is the same with Zeta's printings left out.

Safe to re-run; only the price fields are touched. Needs network, ~20 requests.

Run:  python -m mtg_zeta.update_prices [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from typing import Any

from .config import (
    CARDS_JSON,
    ILLEGAL_BORDERS,
    ILLEGAL_PROMO_TYPES,
    ILLEGAL_SECURITY_STAMPS,
    ILLEGAL_SET_TYPES,
    MIN_EXACT_PRICED,
    PRICE_FINISHES,
    SCRYFALL_SET_CODE,
)
from .scryfall import fetch_oracle_prints, fetch_prints

log = logging.getLogger(__name__)


def _usd(value: str | None) -> float | None:
    return float(value) if value else None


def is_legal_printing(p: dict[str, Any]) -> bool:
    """Whether this physical printing can be played in a sanctioned game."""
    return (
        "paper" in p.get("games", [])
        and not p.get("digital")
        and not p.get("oversized")
        and p.get("set_type") not in ILLEGAL_SET_TYPES
        and p.get("border_color") not in ILLEGAL_BORDERS
        and p.get("security_stamp") not in ILLEGAL_SECURITY_STAMPS
        and not ILLEGAL_PROMO_TYPES & set(p.get("promo_types", []))
    )


def _offers(prints: list[dict[str, Any]]):
    """Every (price, finish, printing) on offer among legal printings."""
    for p in prints:
        if not is_legal_printing(p):
            continue
        for key, finish in PRICE_FINISHES.items():
            price = _usd(p.get("prices", {}).get(key))
            if price is not None:
                yield price, finish, p


def _cheapest(prints: list[dict[str, Any]]) -> dict[str, Any] | None:
    offers = list(_offers(prints))
    if not offers:
        return None
    price, finish, p = min(offers, key=lambda o: o[0])
    return {
        "price_usd": price,
        "finish": finish,
        "set": p["set"],
        "set_name": p["set_name"],
        "collector_number": p["collector_number"],
        "scryfall_uri": p["scryfall_uri"].split("?", 1)[0],
        "zeta": p["set"] == SCRYFALL_SET_CODE,
    }


def apply_prices(db: dict[str, Any]) -> None:
    """Write fresh Scryfall prices into the database in place."""
    exact = {p["id"]: _usd(p["prices"].get("usd")) for p in fetch_prints(refresh=True)}

    every_print = fetch_oracle_prints([c["oracle_id"] for c in db["cards"]])

    for card in db["cards"]:
        for treatment, printing in card["printings"].items():
            if printing["scryfall_id"] not in exact:
                raise ValueError(
                    f"{card['name']} ({treatment}) is no longer in Scryfall's SLZ list"
                )
            printing["price_usd"] = exact[printing["scryfall_id"]]

        prints = every_print[card["oracle_id"]]
        card["cheapest"] = _cheapest(prints)
        card["cheapest_other"] = _cheapest(
            [p for p in prints if p["set"] != SCRYFALL_SET_CODE]
        )

    db["prices_updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db["price_source"] = (
        "Scryfall (TCGplayer market, USD). printings.*.price_usd is that exact "
        "Zeta printing; cheapest is the lowest price in any finish across "
        "tournament-legal paper printings, Zeta's included; cheapest_other "
        "excludes Zeta."
    )


def check(db: dict[str, Any]) -> None:
    """Refuse to write a database that looks like a bad Scryfall response."""
    printings = [p for c in db["cards"] for p in c["printings"].values()]
    priced = sum(p["price_usd"] is not None for p in printings)
    log.info("exact prices: %d/%d printings", priced, len(printings))
    if priced < MIN_EXACT_PRICED * len(printings):
        raise ValueError(
            f"only {priced}/{len(printings)} printings priced "
            f"(floor {MIN_EXACT_PRICED:.0%}); refusing to write"
        )

    for card in db["cards"]:
        for treatment, p in card["printings"].items():
            if p["price_usd"] is None:
                log.info("  no price: #%d %s (%s)", p["collector_number"], card["name"], treatment)

    for field in ("cheapest", "cheapest_other"):
        missing = [c["name"] for c in db["cards"] if c[field] is None]
        if missing:
            log.warning("%d cards have no %s price: %s", len(missing), field, missing)


def write_database(db: dict[str, Any]) -> None:
    CARDS_JSON.parent.mkdir(parents=True, exist_ok=True)
    CARDS_JSON.write_text(
        json.dumps(db, indent="\t", ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh Scryfall prices in cards.json.")
    parser.add_argument("--dry-run", action="store_true", help="fetch and check, don't write")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    db = json.loads(CARDS_JSON.read_text(encoding="utf-8"))
    apply_prices(db)
    check(db)

    zeta_cheapest = sum(bool(c["cheapest"] and c["cheapest"]["zeta"]) for c in db["cards"])
    log.info("Zeta is the cheapest printing for %d/%d cards", zeta_cheapest, len(db["cards"]))

    if args.dry_run:
        log.info("dry run, %s not written", CARDS_JSON.name)
    else:
        write_database(db)
        log.info("wrote %s", CARDS_JSON)


if __name__ == "__main__":
    main()
