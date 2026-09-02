"""Download every SLZ card image from Scryfall.

Run:  python -m mtg_zeta.download_images [--size png] [--treatment negative] [--force]

All three photocopy treatments are real printings with their own Scryfall
images, so nothing is synthesised -- each is downloaded into
images/<treatment>/<scryfall-id>.<ext>. The download is resumable: files that
already exist and decode cleanly are skipped.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

from .config import (
    CARDS_JSON,
    DEFAULT_IMAGE_SIZE,
    SCRYFALL_IMAGE_SIZES,
    TREATMENT_ORDER,
    USER_AGENT,
    treatment_dir,
)

log = logging.getLogger(__name__)

TIMEOUT = 60
# Scryfall asks for 50-100ms between requests; a small pool plus a per-request
# delay keeps us well inside that while still finishing quickly.
WORKERS = 4
DELAY = 0.1


def _is_valid_image(path: Path) -> bool:
    try:
        with Image.open(path) as img:
            img.verify()
        return True
    except Exception:
        return False


def _resized_url(url: str, size: str) -> str:
    """Rewrite a Scryfall image URL to a different rendering."""
    ext = "png" if size == "png" else "jpg"
    head, _, tail = url.partition("/front/")
    if not tail:
        return url
    base = head.rsplit("/", 1)[0]
    stem = tail.rsplit(".", 1)[0]
    return f"{base}/{size}/front/{stem}.{ext}"


def _download_one(
    session: requests.Session, job: dict, size: str, force: bool
) -> tuple[str, str]:
    ext = "png" if size == "png" else "jpg"
    dest = job["dir"] / f"{job['scryfall_id']}.{ext}"
    label = f"{job['name']} [{job['treatment']}]"

    if dest.exists() and not force:
        if _is_valid_image(dest):
            return "skipped", label
        log.warning("re-downloading corrupt file for %s", label)

    url = _resized_url(job["image_url"], size)
    try:
        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        log.error("failed %s: %s", label, exc)
        return "failed", label

    # Write to a temp file first so an interrupted run never leaves a
    # half-written image that later looks like a completed download.
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(response.content)
    if not _is_valid_image(tmp):
        tmp.unlink(missing_ok=True)
        log.error("downloaded file for %s did not decode as an image", label)
        return "failed", label
    tmp.replace(dest)

    time.sleep(DELAY)
    return "downloaded", label


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Zeta Set card images.")
    parser.add_argument(
        "--size", default=DEFAULT_IMAGE_SIZE, choices=SCRYFALL_IMAGE_SIZES,
        help="Scryfall rendering to fetch (default: %(default)s)",
    )
    parser.add_argument(
        "--treatment", action="append", choices=TREATMENT_ORDER,
        help="only fetch these treatments (default: all three)",
    )
    parser.add_argument(
        "--force", action="store_true", help="re-download images that already exist"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    if not CARDS_JSON.exists():
        raise SystemExit(
            f"{CARDS_JSON} not found -- run 'python -m mtg_zeta.build_database' first."
        )
    cards = json.loads(CARDS_JSON.read_text(encoding="utf-8"))["cards"]
    wanted = args.treatment or list(TREATMENT_ORDER)

    jobs = []
    for card in cards:
        for treatment in wanted:
            printing = card["printings"][treatment]
            out_dir = treatment_dir(treatment)
            out_dir.mkdir(parents=True, exist_ok=True)
            jobs.append(
                {
                    "name": card["name"],
                    "treatment": treatment,
                    "dir": out_dir,
                    "scryfall_id": printing["scryfall_id"],
                    "image_url": printing["image_url"],
                }
            )

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    counts = {"downloaded": 0, "skipped": 0, "failed": 0}
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [pool.submit(_download_one, session, j, args.size, args.force) for j in jobs]
        for i, future in enumerate(futures, 1):
            status, label = future.result()
            counts[status] += 1
            if status == "failed":
                failures.append(label)
            if i % 50 == 0 or i == len(futures):
                log.info("%d/%d processed", i, len(futures))

    log.info(
        "done: %d downloaded, %d already present, %d failed",
        counts["downloaded"], counts["skipped"], counts["failed"],
    )
    for treatment in wanted:
        d = treatment_dir(treatment)
        log.info("  %-10s %3d files in %s", treatment, len(list(d.glob("*.*"))), d)
    if failures:
        raise SystemExit(f"{len(failures)} image(s) failed: {failures}")


if __name__ == "__main__":
    main()
