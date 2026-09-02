"""Parsers for the two Zeta Set spoiler pages.

draftsim  -> name, rarity, colour, type line, mana cost, Scryfall image id
manavalue -> name, Scryfall image id, TCGplayer + Cardmarket prices

Both pages carry all 121 cards and agree on both the card names and the
Scryfall image ids, so the two records join cleanly (see build_database).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup

# Scryfall image URLs embed the card's uuid: .../front/a/9/a960...4099.jpg?123
SCRYFALL_ID_RE = re.compile(
    r"/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\."
)

# draftsim writes "mythic"; Wizards' own wording is "mythic rare".
RARITY_ALIASES = {
    "common": "common",
    "uncommon": "uncommon",
    "rare": "rare",
    "mythic": "mythic",
    "mythic rare": "mythic",
}

COLOR_NAMES = {
    "w": "white",
    "u": "blue",
    "b": "black",
    "r": "red",
    "g": "green",
    "m": "multicolor",
    "c": "colorless",
}


class ParseError(RuntimeError):
    """Raised when a source page no longer has the shape we expect."""


def scryfall_id(url: str) -> str:
    match = SCRYFALL_ID_RE.search(url)
    if not match:
        raise ParseError(f"no Scryfall id in image URL: {url!r}")
    return match.group(1)


# --- draftsim ----------------------------------------------------------------


@dataclass
class DraftsimCard:
    name: str
    rarity: str
    color: str
    color_name: str
    type_line: str
    mana_cost: str
    scryfall_id: str
    image_url: str


def parse_draftsim(html: str) -> list[DraftsimCard]:
    """Pull one record per <figure class="card"> on the draftsim spoiler page."""
    soup = BeautifulSoup(html, "lxml")
    figures = soup.select("figure.card")
    if not figures:
        raise ParseError("no 'figure.card' elements found on the draftsim page")

    cards: list[DraftsimCard] = []
    for figure in figures:
        name_el = figure.select_one(".card-name")
        img_el = figure.select_one("img")
        if name_el is None or img_el is None:
            raise ParseError(f"figure missing name or image: {figure!r:.200}")

        raw_rarity = (figure.get("data-rarity") or "").strip().lower()
        if raw_rarity not in RARITY_ALIASES:
            raise ParseError(f"unknown rarity {raw_rarity!r} for {name_el.get_text()!r}")

        color = (figure.get("data-color") or "").strip().lower()
        type_el = figure.select_one(".card-type")
        mana_el = figure.select_one(".mana")
        image_url = img_el.get("src", "")

        cards.append(
            DraftsimCard(
                name=name_el.get_text(strip=True),
                rarity=RARITY_ALIASES[raw_rarity],
                color=color,
                color_name=COLOR_NAMES.get(color, "unknown"),
                type_line=type_el.get_text(strip=True) if type_el else "",
                # aria-label holds the readable cost, e.g. "{2}{W}{W}".
                mana_cost=(mana_el.get("aria-label") or "").strip() if mana_el else "",
                scryfall_id=scryfall_id(image_url),
                image_url=image_url,
            )
        )
    return cards


# --- manavalue ---------------------------------------------------------------


@dataclass
class ManavalueCard:
    name: str
    scryfall_id: str
    image_url: str
    # Nested as prices[vendor][scope][tier][finish], e.g. prices["tcg"]["any"]
    # ["market"]["nonFoil"]. vendor: tcg|cm, scope: any|sld, tier: market|low,
    # finish: nonFoil|foil. Values may be None where the vendor has no listing.
    prices: dict[str, Any] = field(default_factory=dict)


_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[\d+,\s*(".*?")\]\)', re.S)


def _next_flight_stream(soup: BeautifulSoup) -> str:
    """Reassemble the Next.js RSC payload split across self.__next_f.push calls."""
    chunks: list[str] = []
    for script in soup.find_all("script"):
        text = script.string or ""
        if "self.__next_f.push" not in text:
            continue
        for match in _PUSH_RE.finditer(text):
            # Each chunk is a JSON string literal; json.loads unescapes it.
            chunks.append(json.loads(match.group(1)))
    if not chunks:
        raise ParseError("no Next.js flight payload found on the manavalue page")
    return "".join(chunks)


def _extract_json_array(text: str, start: int) -> str:
    """Return the bracket-balanced JSON array beginning at `start`."""
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise ParseError("unbalanced JSON array in the manavalue payload")


def parse_manavalue(html: str) -> list[ManavalueCard]:
    """Pull the structured price records out of the manavalue page.

    The visible DOM only renders TCGplayer market prices, but the page ships a
    full price object per card in its RSC payload, so we read that instead --
    it gives us both vendors and both the market and low tiers.
    """
    soup = BeautifulSoup(html, "lxml")
    stream = _next_flight_stream(soup)

    key = stream.find('"cards":[')
    if key == -1:
        raise ParseError("no 'cards' array in the manavalue payload")
    raw = _extract_json_array(stream, stream.index("[", key))
    entries = json.loads(raw)

    cards: list[ManavalueCard] = []
    for entry in entries:
        image_url = entry.get("imageUrl", "")
        cards.append(
            ManavalueCard(
                name=entry["name"],
                scryfall_id=scryfall_id(image_url),
                image_url=image_url,
                prices=entry.get("prices") or {},
            )
        )
    return cards
