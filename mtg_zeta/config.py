"""Shared constants and paths for the Zeta Set pack simulator."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
IMAGE_DIR = ROOT / "images"
WEB_DIR = ROOT / "web"
DIST_DIR = ROOT / "dist"
DOCS_DIR = ROOT / "docs"

CARDS_JSON = DATA_DIR / "cards.json"

# The official pack shot, and the web-sized copy build_pack_art renders from it.
# The master stays out of web/ because nothing serves it: at 1044x1713 and 1.9 MB
# it is far more than the page ever paints.
PACK_ART_PNG = ROOT / "pack_art.png"
PACK_ART_WEBP = WEB_DIR / "pack.webp"

# The pack renders at 366 CSS px, so 800 covers a 2x display with room to spare.
# Quality is a step above the card art's 70: the artwork is a photocopy, all
# fine grain and hard edges, and that is exactly what a low setting smears.
PACK_ART_WIDTH = 800
PACK_ART_QUALITY = 82

# --- Favicon -----------------------------------------------------------------
# A circle with a white-to-black vertical gradient, error-diffusion dithered to
# pure black and white -- which is what a photocopier does to a gradient, and so
# the same joke the rest of the page is telling.
#
# Rendered at both tab sizes rather than one and scaled: resampling a dither is
# what destroys it, and a 32 shrunk to 16 comes out as flat grey mush.
FAVICON_SIZES = (16, 32)


def favicon_path(size: int) -> Path:
    """Where the rendered tab icon for one size lives."""
    return WEB_DIR / f"favicon-{size}.png"


# Ring width as a fraction of the diameter; 0 leaves the circle bare. The top of
# the gradient is white, so without a rim the icon loses its own silhouette
# against a light tab bar and reads as a half circle.
FAVICON_RING = 0.05

# --- Sources -----------------------------------------------------------------

DRAFTSIM_URL = "https://draftsim.com/mtg-spoilers/the-zeta-set/"
MANAVALUE_URL = "https://www.manavalue.org/secret-lair/the-zeta-set"

SCRYFALL_SET_CODE = "slz"
SCRYFALL_SEARCH_URL = (
    "https://api.scryfall.com/cards/search"
    "?include_extras=true&include_variations=true&order=set"
    f"&q=e%3A{SCRYFALL_SET_CODE}&unique=prints"
)

SCRYFALL_SEARCH_BASE = "https://api.scryfall.com/cards/search"

# Browser UA for the HTML spoiler pages. Scryfall asks API clients to name
# themselves instead, so it gets its own.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SCRYFALL_USER_AGENT = "ZetaPackSimulator/1.0"

# --- Prices ------------------------------------------------------------------
# Scryfall's usd / usd_foil / usd_etched are TCGplayer market prices, refreshed
# once a day. A card's "cheapest" price is the lowest of those across every
# printing that can be played in a sanctioned game, Zeta's own included.
PRICE_FINISHES = {"usd": "nonfoil", "usd_foil": "foil", "usd_etched": "etched"}

# Scryfall's `legalities` belongs to the card, not the printing -- the
# gold-bordered World Championship Chrome Mox reads as vintage-legal -- so
# tournament legality has to be judged from the printing itself.
ILLEGAL_SET_TYPES = {"memorabilia", "token", "minigame"}  # WC decks, CE, 30A, art series
ILLEGAL_BORDERS = {"gold", "silver"}
ILLEGAL_PROMO_TYPES = {"playtest"}
ILLEGAL_SECURITY_STAMPS = {"acorn"}

# update_prices refuses to write if Scryfall returns less than this. At launch,
# 352 of 363 printings had a price and every card had a legal priced printing.
MIN_EXACT_PRICED = 0.80

# Scryfall serves several renderings of each print. "png" is the largest
# (745x1040) and the only one with real transparency on the rounded corners.
SCRYFALL_IMAGE_SIZES = ("small", "normal", "large", "png", "border_crop", "art_crop")
DEFAULT_IMAGE_SIZE = "png"

# The renderings worth carrying in cards.json. "png" is what download_images
# pulls for the local copy; the smaller three are what the hosted build links
# to, so a visitor fetches ~100 KB a card instead of ~500 KB.
DATABASE_IMAGE_SIZES = ("small", "normal", "large", "png")

# --- Image sources -----------------------------------------------------------
# The page can draw card art from either the downloaded images/ tree or straight
# from Scryfall's CDN. Local is the default when running from a checkout; the
# hosted build flips this so it needs no image files at all.

IMAGE_SOURCES = ("local", "scryfall")
DEFAULT_IMAGE_SOURCE = "local"

# Which Scryfall rendering the page links to in "scryfall" mode. Cards render at
# most ~158 CSS px wide, so "normal" (488x680) is already beyond retina.
REMOTE_IMAGE_SIZE = "normal"

# --- Set composition ---------------------------------------------------------

SET_NAME = "Secret Lair x MSCHF: The Zeta Set"
SET_SIZE = 121

# Rarity counts published by Wizards. build_database asserts the scraped set
# matches these, so a source changing shape fails loudly instead of silently
# skewing every expected-value number downstream.
RARITY_COUNTS = {"common": 52, "uncommon": 39, "rare": 20, "mythic": 10}

# --- Print treatments --------------------------------------------------------
# Every card exists in three photocopy treatments, and Scryfall lists all 363
# prints (121 x 3). Scryfall carries no metadata distinguishing them -- no
# promo_types, no frame_effects difference -- but the collector numbers fall
# into three clean blocks of 121, verified against the printed card faces:
#   #34  Animate Dead -> standard      #155 -> negative      #276 -> banding
# So treatment is derived from the collector number: (n - 1) // 121.
#
# `rate` is the per-card probability of that treatment, per the product page.

TREATMENTS = {
    "standard": {
        "rate": 0.85,
        "block": 0,
        "label": "Photocopy",
        "description": "The classic black-and-white photocopy treatment.",
    },
    "negative": {
        "rate": 0.10,
        "block": 1,
        "label": "Photocopy Negative",
        "description": "Inverted colours, for an even more striking look.",
    },
    "banding": {
        "rate": 0.05,
        "block": 2,
        "label": "Color Banding",
        "description": "Jittery cyan/magenta/yellow bands, a temperamental printer.",
    },
}

TREATMENT_ORDER = ("standard", "negative", "banding")
BLOCK_TO_TREATMENT = {t["block"]: name for name, t in TREATMENTS.items()}

TOTAL_PRINTINGS = SET_SIZE * len(TREATMENTS)


def treatment_dir(treatment: str) -> Path:
    """Directory holding the downloaded images for one treatment."""
    return IMAGE_DIR / treatment


def treatment_for_collector_number(number: int) -> str:
    """Map a 1-based SLZ collector number to its print treatment."""
    block = (number - 1) // SET_SIZE
    if block not in BLOCK_TO_TREATMENT:
        raise ValueError(f"collector number {number} is outside the three SLZ blocks")
    return BLOCK_TO_TREATMENT[block]


# --- Booster composition -----------------------------------------------------
# Each Zeta Booster is 7 cards. Slots are drawn from the rarity pools below.

# Listed in the order the cards are laid out when a pack is opened.
PACK_SLOTS = [
    {"name": "common", "label": "Common", "count": 3, "odds": {"common": 1.0}},
    {"name": "uncommon", "label": "Uncommon", "count": 2, "odds": {"uncommon": 1.0}},
    {
        "name": "rare_slot",
        "label": "Rare / Mythic",
        "count": 1,
        "odds": {"rare": 0.75, "mythic": 0.25},
    },
    {
        "name": "wildcard",
        "label": "Wildcard",
        "count": 1,
        "odds": {"common": 0.60, "uncommon": 0.30, "rare": 0.075, "mythic": 0.025},
    },
]

PACK_SIZE = sum(slot["count"] for slot in PACK_SLOTS)

# What one Zeta Booster costs. Nothing scrapes this -- it is not in the card
# data and there is no Zeta-scoped listing to read it off -- so it lives here
# as a stated input rather than a derived one. Anything that puts a price on
# opening packs reads it from here.
PACK_PRICE_USD = 19.92
