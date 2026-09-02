# Zeta Set Pack Simulator

Tools for simulating booster openings of **Secret Lair x MSCHF: The Zeta Set**
(121 cards, 363 printings, 7-card boosters) to get a feel for the expected value
and the shape of the outcome distribution.

## Status

- [x] Scrape and join the card data (name, rarity, colour, type, mana cost, prices)
- [x] Capture all three print treatments with their collector numbers
- [x] Download all 363 card images
- [x] In-browser pack simulator
- [x] Light / dark theme
- [x] Run from local images or straight from Scryfall
- [x] Bundle the whole thing into one shippable HTML file

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Usage

```powershell
# Scrape all sources and write data/cards.json (--refresh re-downloads them)
python -m mtg_zeta.build_database [--refresh]

# Download the 363 card images into images/<treatment>/  (optional -- see below)
python -m mtg_zeta.download_images [--size png] [--treatment negative] [--force]

# Open the simulator
python -m mtg_zeta.serve [--port 8000] [--images local|scryfall] [--no-browser]

# Flatten it into one self-contained HTML file
python -m mtg_zeta.build_site [--images scryfall|embedded|sidecar|local]
                              [--target standalone|artifact]
```

`build_database` and `download_images` are safe to re-run: sources are cached
under `data/raw/`, and images that already exist and decode cleanly are skipped.

### Where the card art comes from

The page resolves each card's image at runtime, so the same code serves a local
checkout and a hosted copy:

| `--images` | Source | Needs |
| --- | --- | --- |
| `local` (default) | `images/<treatment>/<scryfall-id>.png` | `download_images` first (~141 MB) |
| `scryfall` | `cards.scryfall.io`, the `normal` rendering | nothing but a network |

`--images scryfall` skips the download entirely — useful on a fresh checkout and
the mode a hosted copy runs in. The setting is passed to the page as `?images=`,
so you can also flip it in the address bar without restarting the server. The
Scryfall links live in `data/cards.json` (`printings.<treatment>.image_urls`,
with `small` / `normal` / `large` / `png` per printing), which means nothing has
to be resolved against the API at page load.

## The simulator

`web/` is a static page served from the project root, because it reads
`data/cards.json` and the local `images/` directory. It has to be served over
HTTP — opening `web/index.html` off the filesystem fails, since `fetch()` of the
card database is blocked under `file://`. `mtg_zeta.serve` roots a server at the
project directory and opens `/web/`. Append `#open` to the URL to land straight
on an opened pack. (A `build_site` bundle has no `fetch()` to make, so that one
*does* open straight off the filesystem.)

Click the pack and it tears, slides off to the left, and deals its seven cards
rightwards along a line in pack order — 3 common, 2 uncommon, 1 rare/mythic,
1 wildcard — each with its slot, rarity, market price, and a flag when the
print treatment isn't the plain photocopy.

Everything about the odds comes from `data/cards.json`; nothing is hard-coded in
the JavaScript. Simulating 300,000 packs through the shipped code reproduces the
published rates:

| | Simulated | Published |
| --- | --- | --- |
| Rare slot | rare 74.97% / mythic 25.03% | 75 / 25 |
| Wildcard | 60.00 / 29.96 / 7.56 / 2.48 | 60 / 30 / 7.5 / 2.5 |
| Treatments | 85.01 / 9.99 / 5.00 | 85 / 10 / 5 |

A card never appears twice in the same pack.

### Design

Hard edges, crumpled stock, and a deliberately clashing typeface per text
instance drawn from Arial, Cambria, Helvetica, Times New Roman, Open Sans and
Garamond in regular and bold. Each element uses exactly one family; the `f-*`
utility classes in `style.css` are the only way a font is applied, so no single
text instance can mix two. The pack itself is drawn in HTML and CSS rather than
being an image asset, so it stays crisp at any size.

**The masthead.** The title re-sets itself every time a pack is opened, and it
draws from a wider set than the rest of the page — 18 families: the six above
plus Comic Sans, Courier, Trebuchet, Verdana, Papyrus, Palatino, Brush Script,
Copperplate, Franklin Gothic, Century Gothic, Rockwell and Consolas. Each
*character* is rolled separately: its own `<span>`, its own single `f-*` class,
plus weight (25%) and slant (10%) rolled independently on top. The
one-family-per-instance rule holds exactly as written — it is the instances that
got smaller, not the rule that bent. Four details keep it from breaking things:

- No family lands twice in a row. Adjacent matches read as an accident rather
  than a choice, and it is also what guarantees a reroll is always visible.
- Families that alias onto one installed face count as one for that rule. The
  roll compares class names and cannot see what actually rendered, so Helvetica
  next to Arial would look like a repeat on Windows, which ships no Helvetica.
  `TITLE_ALIASES` in `app.js` holds the two pairs that cannot be written out of
  their font stacks; every other chain in `style.css` leads with a face no other
  chain names.
- Each word is wrapped in a `white-space: nowrap` span. Bare per-character
  spans give the browser a break opportunity between every letter, and the
  title wraps mid-word.
- The `<h1>` carries an `aria-label`, because a screen reader walking 32
  one-character elements would spell the title out letter by letter.

`line-height` is pinned on the kicker rather than left to `normal`, so the
header keeps a fixed line box no matter which metrics the roll drags in.

**Light and dark.** The switch in the masthead writes `data-theme` on `<html>`
and remembers the choice in `localStorage`; with nothing stored the OS
preference decides. Light is the base palette in `:root` and dark is the
override, so every colour is defined outside any media query. An inline script
in `<head>` applies a stored choice before the first paint, so reloading never
flashes the wrong theme.

**The paper.** One generated tile serves both themes. Low-frequency
`feTurbulence` is lit by `feDiffuseLighting` to turn the noise into a height
field, then an `feComponentTransfer` linear stretch anchors flat paper at white:
multiplied under light it darkens only the creases and leaves the stock alone,
and the same tile inverted and screened under dark lifts those creases and
leaves the black alone. Two details matter and are easy to get wrong:

- The filter is forced to `color-interpolation-filters="sRGB"`. In the default
  linearRGB an inversion is not a photographic negative — it lands near 25% grey
  rather than black, and the dark theme washes out to a flat slab.
- Without the linear stretch the lit noise spans about 3 levels out of 255. It
  *looks* like a texture in isolation and reads as a uniform dim once composited.

The fine toner speckle over the whole page is a separate, much higher-frequency
tile, desaturated because `feTurbulence` emits RGB noise and would otherwise tint
the paper pink and green.

## Shipping it

`build_site` flattens `web/` plus the database (and optionally the art) into one
file under `dist/`, trimming the card records down to the handful of fields
the page actually reads:

| `--images` | Page | Art alongside | Card art |
| --- | --- | --- | --- |
| `scryfall` | ~150 KB | — | linked from Scryfall's CDN; the visitor fetches only the 7 cards they opened |
| `embedded` | ~12.3 MB | — | all 363 printings inlined as 300 px WebP data URIs; works with no network at all |
| `sidecar` | ~110 KB | 9.5 MB | the same 300 px WebP written to `images/<treatment>/<scryfall-id>.webp` next to the page |
| `local` | ~110 KB | 141 MB | relative to the full-size PNG `images/` tree `download_images` wrote |

`--target standalone` (default) writes a complete HTML document — drop it on any
static host, or just open it. `--target artifact` writes only the page content,
for a host that supplies its own `<!doctype>`, `<head>` and `<body>`.

**Which to use.** `sidecar` is the one for a hosted copy: the page loads in
110 KB and a visitor pulls only the ~30 KB cards a pack actually deals, served
and cached from your own host rather than billed to Scryfall's CDN. Because the
art is a sibling directory rather than a single file, the whole `dist/site/`
folder is the deployable unit — that is why this mode writes `index.html` into
its own directory instead of another `zeta-*.html` beside its images.

`embedded` is what you reach for where external *and* sibling files are blocked
— an artifact host, or an email attachment. It is the only variant that renders
with the network cut entirely, and it pays for that by making the browser pull
all 363 cards (9.2 MB gzipped) before the pack is clickable.

`sidecar` and `local` both resolve art against sibling files, so neither can be
combined with `--target artifact`; the build refuses the pair rather than
writing a page whose every card 404s.

## Data sources

| Source | Provides |
| --- | --- |
| [Scryfall `slz`](https://scryfall.com/sets/slz) | all 363 printings: identity, rarity, collector numbers, images |
| [manavalue.org](https://www.manavalue.org/secret-lair/the-zeta-set) | TCGplayer + Cardmarket prices (market and low tiers) |
| [draftsim.com](https://draftsim.com/mtg-spoilers/the-zeta-set/) | independent rarity cross-check |
| Wizards' product page | booster composition and treatment rates (in `config.py`) |

Scryfall is authoritative for card identity and printings; manavalue supplies
prices (Scryfall has none for SLZ — nothing has traded yet); draftsim is kept
only as an independent check that the rarities agree.

`build_database` fails loudly if the set drifts from what is expected: 363
prints, 121 distinct cards, rarity counts of 52/39/20/10, collector numbers
covering 1–363 exactly, and one printing per treatment per card.

## Print treatments

Every card exists in all three treatments. Scryfall carries no metadata
distinguishing them — no `promo_types`, no `frame_effects` difference — but the
collector numbers fall into three clean blocks of 121, so treatment is derived
as `(collector_number - 1) // 121`. Verified against the printed card faces:

| Treatment | Rate | Collector numbers | Look |
| --- | --- | --- | --- |
| `standard` | 85% | 1–121 | Classic black-and-white photocopy |
| `negative` | 10% | 122–242 | Inverted colours |
| `banding` | 5% | 243–363 | Jittery cyan/magenta/yellow bands |

Because the real images exist on Scryfall, none of them are synthesised.

A pack of 7 has a **67.9%** chance of containing at least one non-standard card
and a **30.2%** chance of containing at least one color-banding card.

## Booster composition

| Slot | Count | Pool |
| --- | --- | --- |
| Common | 3 | 52 commons |
| Uncommon | 2 | 39 uncommons |
| Wildcard | 1 | common 60% / uncommon 30% / rare 7.5% / mythic 2.5% |
| Rare or mythic | 1 | rare 75% / mythic 25% |

## Layout

```text
mtg_zeta/
  config.py           paths, set constants, treatments, booster composition
  fetch.py            HTTP with an on-disk cache under data/raw/
  scryfall.py         Scryfall API client for the SLZ printings
  parsers.py          one parser per HTML source page
  build_database.py   join + validate -> data/cards.json
  download_images.py  resumable image downloader -> images/<treatment>/
  serve.py            local server for the simulator
  build_site.py       flatten web/ into one shippable page -> dist/
web/
  index.html          the simulator
  style.css           themes, the paper, the font system, the animations
  app.js              pack simulation, rendering, image source, theme switch
data/cards.json       the card database
dist/                 build_site output (gitignored)
  site/               --images sidecar: index.html + images/, ready to upload
images/standard/      121 x 744x1040 RGBA PNG
images/negative/      121
images/banding/       121
```

Each card record carries its shared identity and price plus a `printings` map:

```json
{
  "name": "Animate Dead", "rarity": "uncommon", "price_usd": 4.25,
  "printings": {
    "standard": {
      "collector_number": 34, "scryfall_id": "...", "image_file": "....png",
      "image_url": "https://cards.scryfall.io/png/front/...",
      "image_urls": { "small": "...", "normal": "...", "large": "...", "png": "..." }
    },
    "negative": { "collector_number": 155, "...": "..." },
    "banding":  { "collector_number": 276, "...": "..." }
  }
}
```

## Pricing

`build_database` records two USD tiers per card, both TCGplayer, both non-foil
and across all printings:

| Field | Tier | Means |
| --- | --- | --- |
| `price_usd_market` | market | what copies actually change hands for |
| `price_usd` | low | the cheapest single listing — what it costs to acquire |

**The simulator totals `price_usd_market`.** The low tier is one listing, often
a single optimistic or stale copy, and on a set this thin it sits well below
what a card really trades at — 52 of the 121 commons list at $0.01 on the low
tier against a $0.30 median at market. Market is the more honest number to put
on a pack. Which tier the page uses is `PRICE_FIELD` in `app.js`, and both
travel in a `build_site` bundle, so it is a one-line change either way.

The euro equivalents (`price_eur`, `price_eur_market`) and `price_usd_foil` are
recorded too; nothing on the page reads them.

Caveats:

- **Zeta-specific prices do not exist yet.** The set releases 2026-09-02 and no
  Secret-Lair-scoped listings have appeared, so these are a proxy drawn from
  other printings.
- **The treatments have no separate market.** Negative and banding cards will
  probably carry a premium, but nothing has traded, so the simulator models
  treatment *frequency* correctly and treatment *value* not at all.
- The set is non-foil only (`nonfoil_only: true` on Scryfall), which is why the
  non-foil tier is the comparable.

## Snapshot

Scraped 2026-09-01, all 121 cards priced, market basis — what the simulator
shows:

| Rarity | n | Median | Mean | Max |
| --- | --- | --- | --- | --- |
| Common | 52 | $0.30 | $0.75 | $5.17 (Gut Shot) |
| Uncommon | 39 | $1.18 | $2.57 | $11.04 (Clown Car) |
| Rare | 20 | $9.79 | $14.09 | $50.51 (Mycosynth Golem) |
| Mythic | 10 | $29.66 | $44.53 | $153.54 (Chrome Mox) |

A naive mean-based expected value per pack is about **$32.50**, of which $21.70
is the rare/mythic slot alone. Mean is a poor summary of a distribution this
skewed — the point of the simulator is to show the median and the tails instead.

On the cheapest-listing basis the same figures come out at $25.90 a pack
($18.70 from the rare slot). The gap is almost entirely the commons, which the
low tier prices at a $0.01 median against $0.30 at market.
