"""Bundle web/ into a single self-contained HTML file.

Run:  python -m mtg_zeta.build_site [--images scryfall|embedded|local]
                                    [--target standalone|artifact]

The served project is three files plus a 390 KB database plus 141 MB of card
art. This flattens all of that into one page with no sibling files, which is
what you need to drop the simulator on a static host, mail it to somebody, or
publish it as an artifact.

--images decides where the card art in the bundle comes from:

    scryfall  <img src> points at Scryfall's CDN. ~90 KB of HTML; the visitor
              fetches the seven cards they actually opened, nothing more. This
              is the normal choice for a hosted copy.
    embedded  every one of the 363 printings is downscaled and inlined as a
              WebP data URI. Tens of MB of HTML and slow to load, but the page
              then works with no network at all -- which is the only thing that
              works somewhere external images are blocked.
    local     <img src> stays relative to an images/ tree sitting next to the
              file. Useful for a local copy that skips the web server.

--target standalone writes a complete HTML document. --target artifact writes
just the page content -- title, styles, markup, scripts -- for a host that
supplies its own <!doctype>, <head> and <body> wrapper.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .config import (
    CARDS_JSON,
    DIST_DIR,
    REMOTE_IMAGE_SIZE,
    SCRYFALL_IMAGE_SIZES,
    TREATMENT_ORDER,
    WEB_DIR,
    treatment_dir,
)

log = logging.getLogger(__name__)

BUNDLE_SOURCES = ("scryfall", "embedded", "local")
TARGETS = ("standalone", "artifact")

FONTS_URL = (
    "https://fonts.googleapis.com/css2"
    "?family=Open+Sans:ital,wght@0,400;0,700;1,400"
    "&family=EB+Garamond:ital,wght@0,400;0,700;1,400&display=swap"
)

# Cards render at most ~158 CSS px wide, so 300 px covers a 2x display with a
# little room to spare. Past that the bundle grows much faster than it improves.
EMBED_WIDTH = 300
EMBED_QUALITY = 70

# Fields the page actually reads. Everything else in cards.json -- mana costs,
# type lines, the other four price tiers -- is real data that nothing on this
# page touches, and carrying it would be most of the bundle's JSON.
CARD_FIELDS = ("oracle_id", "name", "rarity", "price_usd")
PRINTING_FIELDS = ("scryfall_id", "image_file")


# --- database ---------------------------------------------------------------


def trim_database(db: dict[str, Any], source: str, size: str) -> dict[str, Any]:
    """Strip cards.json down to what the page reads, for the chosen source."""
    cards = []
    for card in db["cards"]:
        trimmed = {k: card[k] for k in CARD_FIELDS}
        printings = {}
        for treatment in TREATMENT_ORDER:
            printing = card["printings"][treatment]
            kept = {k: printing[k] for k in PRINTING_FIELDS}
            if source != "local":
                # One URL per printing rather than all four renderings. Kept
                # for the embedded bundle too, as the fallback app.js uses if
                # a printing is somehow not in window.ZETA_IMAGES.
                kept["image_urls"] = {size: printing["image_urls"][size]}
            printings[treatment] = kept
        trimmed["printings"] = printings
        cards.append(trimmed)

    return {
        "set_name": db["set_name"],
        "set_size": db["set_size"],
        "total_printings": db["total_printings"],
        "generated_at": db["generated_at"],
        "pack": db["pack"],
        "treatments": db["treatments"],
        "images": {"remote_size": size},
        "cards": cards,
    }


# --- embedded art -----------------------------------------------------------


def encode_one(path: Path) -> str:
    """Downscale one card image and return it as a WebP data URI."""
    from PIL import Image

    with Image.open(path) as img:
        # Cards are opaque rectangles once rendered; flattening to RGB drops an
        # alpha channel WebP would otherwise carry for nothing.
        rgb = img.convert("RGB")
        height = round(rgb.height * EMBED_WIDTH / rgb.width)
        small = rgb.resize((EMBED_WIDTH, height), Image.LANCZOS)

    buffer = io.BytesIO()
    small.save(buffer, "WEBP", quality=EMBED_QUALITY, method=5)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/webp;base64,{encoded}"


def embed_images(db: dict[str, Any]) -> dict[str, str]:
    """Inline every printing, keyed by Scryfall id -- what app.js looks up."""
    jobs = []
    for card in db["cards"]:
        for treatment in TREATMENT_ORDER:
            printing = card["printings"][treatment]
            path = treatment_dir(treatment) / printing["image_file"]
            if not path.exists():
                raise SystemExit(
                    f"{path} is missing -- '--images embedded' inlines the "
                    "downloaded art, so run 'python -m mtg_zeta.download_images' "
                    "first (or bundle with '--images scryfall' instead)."
                )
            jobs.append((printing["scryfall_id"], path))

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        # Pillow drops the GIL across resize and encode, so threads are enough.
        encoded = list(pool.map(lambda job: encode_one(job[1]), jobs))

    images = {scryfall_id: uri for (scryfall_id, _), uri in zip(jobs, encoded)}
    total = sum(len(v) for v in images.values())
    log.info(
        "embedded %d images at %dpx in %.1fs (%.1f MB of data URIs)",
        len(images), EMBED_WIDTH, time.monotonic() - started, total / 1e6,
    )
    return images


# --- assembly ---------------------------------------------------------------


def js_literal(value: Any) -> str:
    """JSON safe to sit inside a <script> block."""
    # A "</script>" anywhere in the data would close the block early; escaping
    # the slash is invisible to JSON.parse and to the JS parser alike.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "</", "<\\/"
    )


def page_body(html: str) -> str:
    """The markup between <body> and </body>, minus the sibling-file tags."""
    body = html.split("<body>", 1)[1].rsplit("</body>", 1)[0]
    # app.js is inlined below, so its <script src> would 404.
    return body.replace('<script src="app.js"></script>', "").strip()


def head_scripts(html: str) -> str:
    """Inline <script> blocks from <head>, which the artifact target has no head
    to keep. The theme bootstrap lives there for a reason -- it has to run
    before the first paint -- so it moves to the top of the body instead."""
    head = html.split("</head>", 1)[0]
    return "\n".join(re.findall(r"<script>.*?</script>", head, re.S))


def build(source: str, target: str, size: str) -> str:
    db = json.loads(CARDS_JSON.read_text(encoding="utf-8"))
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    config: dict[str, Any] = {"imageSource": source}
    if source == "scryfall":
        config["remoteSize"] = size
    if source == "local":
        # A bundle sits at the top of the tree, not inside web/.
        config["localBase"] = "images"

    blocks = [
        f"<script>window.ZETA_CONFIG = {js_literal(config)};</script>",
        f"<script>window.ZETA_DATA = {js_literal(trim_database(db, source, size))};</script>",
    ]
    if source == "embedded":
        blocks.append(
            f"<script>window.ZETA_IMAGES = {js_literal(embed_images(db))};</script>"
        )
    blocks.append(f"<script>\n{js}\n</script>")
    scripts = "\n".join(blocks)

    # One source of truth for the name: the artifact target has no <head>
    # to carry index.html's own <title> through, so lift it instead.
    title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()

    if target == "artifact":
        # The host supplies <!doctype>, <head> and <body>, so the fonts have to
        # come in through the stylesheet rather than a <link> in <head>.
        return (
            f"<title>{title}</title>\n"
            f'<style>\n@import url("{FONTS_URL}");\n\n{css}\n</style>\n\n'
            f"{head_scripts(html)}\n\n{page_body(html)}\n\n{scripts}\n"
        )

    # Standalone: keep the original document, swapping each sibling-file
    # reference for its contents. The Google Fonts <link> stays as it is.
    html = re.sub(
        r'<link rel="stylesheet" href="style\.css">',
        f"<style>\n{css}\n</style>",
        html,
        count=1,
    )
    html = html.replace('<script src="app.js"></script>', scripts, 1)
    return html


def main() -> None:
    parser = argparse.ArgumentParser(description="Bundle the simulator into one file.")
    parser.add_argument(
        "--images", choices=BUNDLE_SOURCES, default="scryfall",
        help="where the bundled page gets card art (default: %(default)s)",
    )
    parser.add_argument(
        "--target", choices=TARGETS, default="standalone",
        help="whole document, or page content only (default: %(default)s)",
    )
    parser.add_argument(
        "--size", choices=SCRYFALL_IMAGE_SIZES, default=REMOTE_IMAGE_SIZE,
        help="Scryfall rendering to link, for --images scryfall "
             "(default: %(default)s)",
    )
    parser.add_argument("--out", type=Path, help="output file (default: dist/...)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    if not CARDS_JSON.exists():
        raise SystemExit(
            f"{CARDS_JSON} not found -- run 'python -m mtg_zeta.build_database' first."
        )

    out = args.out or DIST_DIR / f"zeta-{args.target}-{args.images}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    page = build(args.images, args.target, args.size)
    out.write_text(page, encoding="utf-8")

    log.info("wrote %s (%.2f MB)", out, len(page.encode("utf-8")) / 1e6)
    if args.images == "local":
        log.info("copy images/ next to it: %s", out.parent / "images")
    elif args.images == "embedded":
        log.info("no network needed -- the art travels inside the file")


if __name__ == "__main__":
    main()
