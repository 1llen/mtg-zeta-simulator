"""Re-encode the official pack artwork for the page.

Run:  python -m mtg_zeta.build_pack_art [--width 800] [--quality 82] [--force]

pack_art.png is the master: the official Secret Lair x MSCHF pack shot, 1044 x
1713 and 1.9 MB, which is far more than the page ever paints. This renders the
web-sized copy the simulator actually loads.

The result is committed as web/pack.webp rather than built on demand, because
`serve.py` serves web/ straight off a checkout with no build step in front of
it. Re-run this after replacing the master; build_site inlines whatever is
there at bundle time and does not regenerate it.

Alpha is kept. It covers barely 1% of the image -- the top row and a hairline
of edge antialiasing -- but flattening it would mean choosing a background
colour for the page to disagree with in one of its two themes.
"""

from __future__ import annotations

import argparse
import logging

from .config import (
    PACK_ART_PNG,
    PACK_ART_QUALITY,
    PACK_ART_WEBP,
    PACK_ART_WIDTH,
)

log = logging.getLogger(__name__)


def render(width: int, quality: int) -> tuple[int, int, int]:
    """Write the web-sized copy. Returns (width, height, bytes written)."""
    from PIL import Image

    with Image.open(PACK_ART_PNG) as src:
        # RGBA whatever the master arrives as, so the encode below is one path.
        rgba = src.convert("RGBA")
        height = round(rgba.height * width / rgba.width)
        small = rgba.resize((width, height), Image.LANCZOS)

    PACK_ART_WEBP.parent.mkdir(parents=True, exist_ok=True)
    small.save(PACK_ART_WEBP, "WEBP", quality=quality, method=6)
    return width, height, PACK_ART_WEBP.stat().st_size


def main() -> None:
    parser = argparse.ArgumentParser(description="Render web/pack.webp from the master.")
    parser.add_argument("--width", type=int, default=PACK_ART_WIDTH)
    parser.add_argument("--quality", type=int, default=PACK_ART_QUALITY)
    parser.add_argument(
        "--force", action="store_true",
        help="re-render even when the copy is newer than the master",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    if not PACK_ART_PNG.exists():
        raise SystemExit(
            f"{PACK_ART_PNG} not found -- the official pack shot is the master "
            "this renders from."
        )

    if (
        not args.force
        and PACK_ART_WEBP.exists()
        and PACK_ART_WEBP.stat().st_mtime >= PACK_ART_PNG.stat().st_mtime
        and args.width == PACK_ART_WIDTH
        and args.quality == PACK_ART_QUALITY
    ):
        log.info("%s is already newer than the master -- pass --force to redo it",
                 PACK_ART_WEBP)
        return

    width, height, size = render(args.width, args.quality)
    log.info(
        "wrote %s (%dx%d, %.0f KB, quality %d)",
        PACK_ART_WEBP, width, height, size / 1024, args.quality,
    )


if __name__ == "__main__":
    main()
