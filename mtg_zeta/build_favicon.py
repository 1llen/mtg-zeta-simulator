"""Render the tab icon.

Run:  python -m mtg_zeta.build_favicon [--ring 0.05] [--force]

A circle with a vertical gradient, white at the top and black at the bottom,
error-diffusion dithered to pure black and white. A photocopier renders a
gradient exactly this way, so the icon is the same joke as the rest of the page
rather than a smooth ramp that would look like it wandered in from another site.

Two sizes are written, `web/favicon-16.png` and `web/favicon-32.png`, because
resampling a dither is precisely what destroys it: a 32 shrunk to 16 by the
browser comes out as flat grey. Both are committed so a checkout serves the
page without a build, and `build_site` inlines them as data URIs.

The interior is one bit deep, but the file is not: the circle's edge is carried
in an anti-aliased alpha channel, so the silhouette stays round while the fill
stays rough. Masking a dither with a hard-edged circle instead would put stair
steps around the rim at exactly the size they are most visible.
"""

from __future__ import annotations

import argparse
import logging

from .config import FAVICON_RING, FAVICON_SIZES, favicon_path

log = logging.getLogger(__name__)

# The circle and the ring are drawn this many times oversized and averaged down,
# which is where the edge's smooth alpha comes from.
SUPERSAMPLE = 8

# A resampled ring lands somewhere between 0 and 255; this is where it starts
# counting as ink. Tuned so the rim reads as a hairline at 16px rather than
# swallowing the first row of the gradient.
RING_THRESHOLD = 110


def render(size: int, ring: float):
    """One icon: dithered gradient, optional rim, anti-aliased circular alpha."""
    from PIL import Image, ImageDraw

    # White at the top, black at the bottom, before the dither turns the ramp
    # into a spray of two-tone pixels. linear_gradient runs the other way --
    # black at the top -- so it is inverted on the way in.
    ramp = Image.linear_gradient("L").point(lambda v: 255 - v)
    ramp = ramp.resize((size, size), Image.BILINEAR)
    fill = ramp.convert("1", dither=Image.FLOYDSTEINBERG).convert("L")

    big = size * SUPERSAMPLE
    circle = Image.new("L", (big, big), 0)
    ImageDraw.Draw(circle).ellipse((0, 0, big - 1, big - 1), fill=255)

    if ring:
        inset = round(ring * big)
        rim = circle.copy()
        ImageDraw.Draw(rim).ellipse(
            (inset, inset, big - 1 - inset, big - 1 - inset), fill=0
        )
        rim = rim.resize((size, size), Image.LANCZOS).point(
            lambda v: 255 if v > RING_THRESHOLD else 0
        )
        # The rim is ink, so it darkens the fill rather than compositing over it.
        fill = Image.composite(Image.new("L", (size, size), 0), fill, rim)

    icon = fill.convert("RGB")
    icon.putalpha(circle.resize((size, size), Image.LANCZOS))
    return icon


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the tab icon.")
    parser.add_argument(
        "--ring", type=float, default=FAVICON_RING,
        help="rim width as a fraction of the diameter, 0 for none "
             "(default: %(default)s)",
    )
    parser.add_argument(
        "--force", action="store_true", help="rewrite icons that already exist",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    existing = [s for s in FAVICON_SIZES if favicon_path(s).exists()]
    if existing and not args.force and args.ring == FAVICON_RING:
        log.info(
            "%s already rendered -- pass --force to redo them",
            ", ".join(favicon_path(s).name for s in existing),
        )
        return

    for size in FAVICON_SIZES:
        out = favicon_path(size)
        out.parent.mkdir(parents=True, exist_ok=True)
        render(size, args.ring).save(out, "PNG", optimize=True)
        log.info("wrote %s (%dx%d, %d bytes)", out, size, size, out.stat().st_size)


if __name__ == "__main__":
    main()
