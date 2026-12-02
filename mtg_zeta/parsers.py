"""Parser for the draftsim Zeta Set spoiler page.

draftsim -> name, rarity, colour, type line, mana cost, Scryfall image id

build_database keeps it as an independent check on Scryfall's rarities.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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
