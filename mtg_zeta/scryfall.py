"""Scryfall client: the SLZ printings, and every printing of a given card.

Scryfall is the authority on card identity, images and -- now that the set has
traded -- prices.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests

from .config import (
    RAW_DIR,
    SCRYFALL_SEARCH_BASE,
    SCRYFALL_SEARCH_URL,
    SCRYFALL_USER_AGENT,
    TOTAL_PRINTINGS,
)

log = logging.getLogger(__name__)

TIMEOUT = 30
# Scryfall rate-limits /cards/search harder than the rest of the API, and
# ignoring a 429 risks a network block. Everything here is a search.
DELAY = 0.5
RETRIES = 2
# Cards per OR'd oracle search, kept well inside Scryfall's query length limit.
ORACLE_BATCH = 20

CACHE_PATH = RAW_DIR / "scryfall_slz.json"

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update(
            {"User-Agent": SCRYFALL_USER_AGENT, "Accept": "application/json"}
        )
    return _session


def _get(url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    """GET one API page, waiting out rate limits and server errors."""
    for attempt in range(RETRIES + 1):
        response = session().get(url, params=params, timeout=TIMEOUT)
        time.sleep(DELAY)
        if response.status_code in (429, 500, 502, 503, 504) and attempt < RETRIES:
            wait = int(response.headers.get("Retry-After", 0)) or 10 * 2 ** attempt
            log.warning("HTTP %d, retrying in %ds", response.status_code, wait)
            time.sleep(wait + 1)
            continue
        response.raise_for_status()
        return response.json()
    raise AssertionError("unreachable")


def search(url: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Every result of a search, following the API's pagination."""
    cards: list[dict[str, Any]] = []
    next_url: str | None = url
    while next_url:
        log.debug("GET        %s %s", next_url, params or "")
        page = _get(next_url, params)
        cards.extend(page.get("data", []))
        # next_page carries the query itself, so params only go on the first.
        next_url, params = page.get("next_page"), None
    return cards


def in_booster(print_obj: dict[str, Any]) -> bool:
    """True for the 363 pack printings; false for SLZ bonus cards (#364 on)."""
    number = print_obj["collector_number"]
    return number.isdigit() and 1 <= int(number) <= TOTAL_PRINTINGS


def fetch_prints(refresh: bool = False) -> list[dict[str, Any]]:
    """Return every SLZ printing that can come out of a pack."""
    if CACHE_PATH.exists() and not refresh:
        log.info("cache hit  %s", CACHE_PATH.name)
        prints = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    else:
        log.info("GET        %s", SCRYFALL_SEARCH_URL)
        prints = search(SCRYFALL_SEARCH_URL)
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(prints), encoding="utf-8")
        log.info("cached     %s (%d prints)", CACHE_PATH.name, len(prints))
    return [p for p in prints if in_booster(p)]


def _oracle_id(print_obj: dict[str, Any]) -> str | None:
    # Reversible cards carry the oracle id on their faces instead.
    faces = print_obj.get("card_faces") or [{}]
    return print_obj.get("oracle_id") or faces[0].get("oracle_id")


def fetch_oracle_prints(oracle_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Every printing of each card, in any set, extras and variants included."""
    wanted = set(oracle_ids)
    by_oracle: dict[str, list[dict[str, Any]]] = {o: [] for o in oracle_ids}
    for start in range(0, len(oracle_ids), ORACLE_BATCH):
        batch = oracle_ids[start : start + ORACLE_BATCH]
        log.info("printings  cards %d-%d of %d", start + 1, start + len(batch), len(oracle_ids))
        query = " or ".join(f"oracleid:{o}" for o in batch)
        for p in search(
            SCRYFALL_SEARCH_BASE,
            {
                "q": f"({query})",
                "unique": "prints",
                "include_extras": "true",
                "include_variations": "true",
            },
        ):
            if _oracle_id(p) in wanted:
                by_oracle[_oracle_id(p)].append(p)
    return by_oracle
