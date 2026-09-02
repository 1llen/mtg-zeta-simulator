"""Fetching source pages, with an on-disk cache.

Both spoiler pages are fully server-rendered, so a plain GET is enough -- no
browser automation needed. Responses are cached under data/raw/ so that
re-parsing (the part that actually changes while developing) never re-hits
someone else's server.
"""

from __future__ import annotations

import logging
from pathlib import Path

import requests

from .config import DRAFTSIM_URL, MANAVALUE_URL, RAW_DIR, USER_AGENT

log = logging.getLogger(__name__)

TIMEOUT = 30


def fetch_text(url: str, cache_path: Path, refresh: bool = False) -> str:
    """Return the body of `url`, reading from / writing to `cache_path`."""
    if cache_path.exists() and not refresh:
        log.info("cache hit  %s", cache_path.name)
        return cache_path.read_text(encoding="utf-8")

    log.info("GET        %s", url)
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    response.raise_for_status()
    # Let requests' own decoding stand, but fall back to UTF-8 when the server
    # sends no charset (it otherwise guesses latin-1 and mangles card names).
    if response.encoding is None or response.encoding.lower() == "iso-8859-1":
        response.encoding = response.apparent_encoding or "utf-8"

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(response.text, encoding="utf-8")
    log.info("cached     %s (%d bytes)", cache_path.name, len(response.text))
    return response.text


def fetch_draftsim(refresh: bool = False) -> str:
    return fetch_text(DRAFTSIM_URL, RAW_DIR / "draftsim.html", refresh)


def fetch_manavalue(refresh: bool = False) -> str:
    return fetch_text(MANAVALUE_URL, RAW_DIR / "manavalue.html", refresh)
