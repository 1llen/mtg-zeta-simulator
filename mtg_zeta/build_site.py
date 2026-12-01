"""Bundle web/ into a single self-contained HTML file.

Run:  python -m mtg_zeta.build_site [--images scryfall|embedded|sidecar|local]
                                    [--target standalone|artifact]

The served project is three files plus a 390 KB database plus 141 MB of card
art. This flattens all of that into one page, which is what you need to drop
the simulator on a static host, mail it to somebody, or publish it as an
artifact.

--images decides where the card art in the bundle comes from:

    scryfall  <img src> points at Scryfall's CDN. ~90 KB of HTML; the visitor
              fetches the seven cards they actually opened, nothing more.
              Cheap to host, but it is Scryfall paying for the bandwidth.
    embedded  every one of the 363 printings is downscaled and inlined as a
              WebP data URI. Tens of MB of HTML and slow to load, but the page
              then works with no network at all -- which is the only thing that
              works somewhere external images are blocked.
    sidecar   the same downscaled WebP, written as files beside the page
              instead of into it. ~10 MB across 363 files, of which a visitor
              fetches only the cards they open, from your host and cached
              normally. The right choice for a hosted copy.
    local     <img src> stays relative to an images/ tree sitting next to the
              file, the full-size PNGs download_images wrote. Useful for a
              local copy that skips the web server.

--target standalone writes a complete HTML document. --target artifact writes
just the page content -- title, styles, markup, scripts -- for a host that
supplies its own <!doctype>, <head> and <body> wrapper. An artifact host serves
no sibling files, so it rules out --images sidecar and local.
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
    PACK_ART_WEBP,
    REMOTE_IMAGE_SIZE,
    SCRYFALL_IMAGE_SIZES,
    TREATMENT_ORDER,
    WEB_DIR,
    favicon_path,
    treatment_dir,
)

log = logging.getLogger(__name__)

BUNDLE_SOURCES = ("scryfall", "embedded", "sidecar", "local")
TARGETS = ("standalone", "artifact")

# Sources whose <img src> resolves against an images/ tree beside the page
# rather than a CDN or a data URI. The page calls both of these "local" -- the
# only difference is whether the build emits that tree or expects one already.
SIDELOADED = ("local", "sidecar")

FONTS_URL = (
    "https://fonts.googleapis.com/css2"
    "?family=Open+Sans:ital,wght@0,400;0,700;1,400"
    "&family=EB+Garamond:ital,wght@0,400;0,700;1,400&display=swap"
)

# Cards render at most ~158 CSS px wide, so 300 px covers a 2x display with a
# little room to spare. Past that the art grows much faster than it improves.
# Shared by --images embedded and --images sidecar: identical encode, and only
# whether the result lands inside the page or beside it differs.
ART_WIDTH = 300
ART_QUALITY = 70

# Fields the page actually reads. Everything else in cards.json -- mana costs,
# type lines, the older manavalue price tiers -- is real data that nothing on
# this page touches, and carrying it would be most of the bundle's JSON.
CARD_FIELDS = ("oracle_id", "name", "rarity")
# collector_number lets the "?" say which treatment a Zeta "cheapest" is.
PRINTING_FIELDS = ("scryfall_id", "image_file", "price_usd", "collector_number")
# card.cheapest and card.cheapest_other, minus the Scryfall link nothing shows.
CHEAPEST_FIELDS = ("price_usd", "finish", "set_name", "collector_number", "zeta")


# --- database ---------------------------------------------------------------


def webp_name(printing: dict[str, Any]) -> str:
    """Filename for one printing inside an emitted WebP tree."""
    return f"{printing['scryfall_id']}.webp"


def trim_database(db: dict[str, Any], source: str, size: str) -> dict[str, Any]:
    """Strip cards.json down to what the page reads, for the chosen source."""
    cards = []
    for card in db["cards"]:
        trimmed = {k: card[k] for k in CARD_FIELDS}
        for field in ("cheapest", "cheapest_other"):
            offer = card[field]
            trimmed[field] = offer and {k: offer[k] for k in CHEAPEST_FIELDS}
        printings = {}
        for treatment in TREATMENT_ORDER:
            printing = card["printings"][treatment]
            kept = {k: printing[k] for k in PRINTING_FIELDS}
            if source == "sidecar":
                # The emitted tree is WebP keyed by Scryfall id, not the PNG
                # download_images wrote, so the page needs the new name.
                kept["image_file"] = webp_name(printing)
            if source not in SIDELOADED:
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
        "prices_updated_at": db.get("prices_updated_at"),
        "pack": db["pack"],
        "treatments": db["treatments"],
        "images": {"remote_size": size},
        "cards": cards,
    }


# --- downscaled art ---------------------------------------------------------
# Two destinations, one encode: --images embedded turns each card into a data
# URI inside the page, --images sidecar writes the same bytes to a file next
# to it.

# One print to re-encode: which treatment it belongs to, its record in the
# database, and the downloaded PNG to read.
ArtJob = tuple[str, dict[str, Any], Path]


def encode_one(path: Path) -> bytes:
    """Downscale one card image and return it as WebP bytes."""
    from PIL import Image

    with Image.open(path) as img:
        # Cards are opaque rectangles once rendered; flattening to RGB drops an
        # alpha channel WebP would otherwise carry for nothing.
        rgb = img.convert("RGB")
        height = round(rgb.height * ART_WIDTH / rgb.width)
        small = rgb.resize((ART_WIDTH, height), Image.LANCZOS)

    buffer = io.BytesIO()
    small.save(buffer, "WEBP", quality=ART_QUALITY, method=5)
    return buffer.getvalue()


def art_jobs(db: dict[str, Any], source: str) -> list[ArtJob]:
    """Every printing paired with its downloaded PNG, checked to be present."""
    jobs: list[ArtJob] = []
    for card in db["cards"]:
        for treatment in TREATMENT_ORDER:
            printing = card["printings"][treatment]
            path = treatment_dir(treatment) / printing["image_file"]
            if not path.exists():
                raise SystemExit(
                    f"{path} is missing -- '--images {source}' re-encodes the "
                    "downloaded art, so run 'python -m mtg_zeta.download_images' "
                    "first (or bundle with '--images scryfall' instead)."
                )
            jobs.append((treatment, printing, path))
    return jobs


def encode_all(jobs: list[ArtJob]) -> list[bytes]:
    """Re-encode every job in parallel, in the order given."""
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        # Pillow drops the GIL across resize and encode, so threads are enough.
        blobs = list(pool.map(lambda job: encode_one(job[2]), jobs))

    log.info(
        "encoded %d images at %dpx in %.1fs (%.1f MB of WebP)",
        len(blobs), ART_WIDTH, time.monotonic() - started,
        sum(len(b) for b in blobs) / 1e6,
    )
    return blobs


def embed_images(db: dict[str, Any]) -> dict[str, str]:
    """Inline every printing, keyed by Scryfall id -- what app.js looks up."""
    jobs = art_jobs(db, "embedded")
    blobs = encode_all(jobs)

    images = {
        printing["scryfall_id"]: "data:image/webp;base64,"
        + base64.b64encode(blob).decode("ascii")
        for (_, printing, _), blob in zip(jobs, blobs)
    }
    total = sum(len(v) for v in images.values())
    log.info("inlined %.1f MB of data URIs", total / 1e6)
    return images


def write_images(db: dict[str, Any], out_dir: Path) -> None:
    """Write every printing under out_dir/images/<treatment>/<id>.webp.

    The same encode embed_images inlines, laid out where the page's "local"
    mode already looks for it, so a visitor fetches only the seven cards a
    pack actually deals instead of all 363 up front.
    """
    jobs = art_jobs(db, "sidecar")
    blobs = encode_all(jobs)

    root = out_dir / "images"
    for treatment in TREATMENT_ORDER:
        (root / treatment).mkdir(parents=True, exist_ok=True)

    written = 0
    for (treatment, printing, _), blob in zip(jobs, blobs):
        (root / treatment / webp_name(printing)).write_bytes(blob)
        written += len(blob)

    log.info("wrote %d images to %s (%.1f MB)", len(jobs), root, written / 1e6)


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


# Binary siblings index.html reaches for, and the attribute each is reached by.
# Every target inlines all of them, not just the ones that cannot serve sibling
# files: these are the opening screen's own artwork and its tab icon, all of
# them wanted before anything else is on screen, and together they are under
# 90 KB -- cheaper inlined than as three more round trips.
WEB_ASSETS = (
    ("src", PACK_ART_WEBP, "image/webp", "build_pack_art"),
    ("href", favicon_path(32), "image/png", "build_favicon"),
    ("href", favicon_path(16), "image/png", "build_favicon"),
)


def inline_web_assets(html: str) -> str:
    """Swap each sibling-file reference in index.html for a data URI."""
    for attribute, path, mime, maker in WEB_ASSETS:
        needle = f'{attribute}="{path.name}"'
        found = html.count(needle)
        if found != 1:
            raise SystemExit(
                f"expected exactly one {needle} in index.html, found {found} -- "
                "the bundler rewrites that one reference and would otherwise "
                f"ship a page whose {path.name} 404s."
            )
        if not path.exists():
            raise SystemExit(
                f"{path} is missing -- run 'python -m mtg_zeta.{maker}' to "
                "render it."
            )

        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        html = html.replace(
            needle, f'{attribute}="data:{mime};base64,{encoded}"', 1
        )
    return html


def head_scripts(html: str) -> str:
    """Inline <script> blocks from <head>, which the artifact target has no head
    to keep. The theme bootstrap lives there for a reason -- it has to run
    before the first paint -- so it moves to the top of the body instead."""
    head = html.split("</head>", 1)[0]
    return "\n".join(re.findall(r"<script>.*?</script>", head, re.S))


def build(source: str, target: str, size: str, out_dir: Path) -> str:
    db = json.loads(CARDS_JSON.read_text(encoding="utf-8"))
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # Before either target splits the document up, so both get it.
    html = inline_web_assets(html)

    # The page knows three sources; "sidecar" is a build-time distinction on top
    # of "local", emitting the tree that local mode merely expects to find.
    config: dict[str, Any] = {
        "imageSource": "local" if source == "sidecar" else source
    }
    if source == "scryfall":
        config["remoteSize"] = size
    if source in SIDELOADED:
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
    elif source == "sidecar":
        # Nothing to add to the page -- the art lands beside it instead.
        write_images(db, out_dir)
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

    if args.target == "artifact" and args.images in SIDELOADED:
        raise SystemExit(
            f"--images {args.images} resolves card art against sibling files, "
            "which an artifact host does not serve -- use '--images embedded' "
            "with '--target artifact'."
        )

    if args.out:
        out = args.out
    elif args.images == "sidecar":
        # Page and art are one deployable unit here, so the whole directory is
        # what gets uploaded. Give it a name that says so, rather than dropping
        # another zeta-*.html into dist/ beside an images/ tree only it uses.
        out = DIST_DIR / "site" / "index.html"
    else:
        out = DIST_DIR / f"zeta-{args.target}-{args.images}.html"

    out.parent.mkdir(parents=True, exist_ok=True)
    page = build(args.images, args.target, args.size, out.parent)
    out.write_text(page, encoding="utf-8")

    log.info("wrote %s (%.2f MB)", out, len(page.encode("utf-8")) / 1e6)
    if args.images == "local":
        log.info("copy images/ next to it: %s", out.parent / "images")
    elif args.images == "embedded":
        log.info("no network needed -- the art travels inside the file")
    elif args.images == "sidecar":
        log.info("deploy the whole directory: %s", out.parent)


if __name__ == "__main__":
    main()
