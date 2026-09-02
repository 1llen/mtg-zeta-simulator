"""Serve the simulator locally.

Run:  python -m mtg_zeta.serve [--port 8000] [--images local|scryfall]
                               [--no-browser]

The page lives in web/ but reads ../data/cards.json and ../images/, so the
server roots at the project directory and opens /web/ in the browser. Opening
web/index.html straight off the filesystem will not work -- fetch() of the
card database is blocked under file://.

--images picks where card art comes from and is passed to the page as a query
parameter, so it is also switchable in the browser without a restart:

    local     images/<treatment>/<scryfall-id>.png, downloaded beforehand
              -- full-size PNGs, works offline, needs ~141 MB on disk
    scryfall  linked straight from Scryfall's CDN -- nothing to download,
              which is also how the hosted build runs
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import webbrowser

from .config import (
    CARDS_JSON,
    DEFAULT_IMAGE_SOURCE,
    IMAGE_DIR,
    IMAGE_SOURCES,
    ROOT,
    TREATMENT_ORDER,
)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Same as the default handler, minus a log line for every image."""

    def log_message(self, fmt: str, *args) -> None:
        if args and isinstance(args[0], str) and " /images/" in args[0]:
            return
        super().log_message(fmt, *args)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the Zeta Set simulator.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--images",
        choices=IMAGE_SOURCES,
        default=DEFAULT_IMAGE_SOURCE,
        help="where card art comes from (default: %(default)s)",
    )
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if not CARDS_JSON.exists():
        raise SystemExit(
            f"{CARDS_JSON} not found -- run 'python -m mtg_zeta.build_database' first."
        )

    # Only --images local needs the downloaded tree; --images scryfall runs
    # against a checkout that has never called download_images.
    if args.images == "local":
        missing = [t for t in TREATMENT_ORDER if not (IMAGE_DIR / t).is_dir()]
        if missing:
            raise SystemExit(
                f"no images for {', '.join(missing)} -- run "
                "'python -m mtg_zeta.download_images' first, or start with "
                "'--images scryfall' to link them from Scryfall instead."
            )

    handler = functools.partial(QuietHandler, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    url = f"http://localhost:{args.port}/web/?images={args.images}"

    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
        print(f"Zeta Set simulator -> {url}   (Ctrl+C to stop)")
        print(f"card art: {args.images}")
        if not args.no_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nstopped")


if __name__ == "__main__":
    main()
