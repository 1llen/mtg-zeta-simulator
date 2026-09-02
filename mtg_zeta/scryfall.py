"""Scryfall client for the SLZ (Zeta Set) printings.

Scryfall lists all 363 SLZ prints -- every card in each of its three photocopy
treatments -- with the collector number that identifies the physical card. It
carries no prices for this set (nothing has traded yet), so pricing still comes
from manavalue; Scryfall is the authority on card identity and images.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests

from .config import RAW_DIR, SCRYFALL_SEARCH_URL, USER_AGENT

log = logging.getLogger(__name__)

TIMEOUT = 30
# Scryfall's API guidelines ask for 50-100ms between requests.
DELAY = 0.1

CACHE_PATH = RAW_DIR / "scryfall_slz.json"


def fetch_prints(refresh: bool = False) -> list[dict[str, Any]]:
    """Return every SLZ print, following the API's pagination."""
    if CACHE_PATH.exists() and not refresh:
        log.info("cache hit  %s", CACHE_PATH.name)
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})

    prints: list[dict[str, Any]] = []
    url: str | None = SCRYFALL_SEARCH_URL
    while url:
        log.info("GET        %s", url)
        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()
        page = response.json()
        prints.extend(page.get("data", []))
        url = page.get("next_page")
        time.sleep(DELAY)

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(prints), encoding="utf-8")
    log.info("cached     %s (%d prints)", CACHE_PATH.name, len(prints))
    return prints
