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
- [x] Expected value: exact per slot, simulated for the distribution
- [x] Chart plates for the README, rendered light and dark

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

# Re-render web/pack.webp from pack_art.png (only after replacing the master)
python -m mtg_zeta.build_pack_art [--width 800] [--quality 82] [--force]

# Redraw the tab icon -> web/favicon-16.png, web/favicon-32.png
python -m mtg_zeta.build_favicon [--ring 0.05] [--force]

# Open the simulator
python -m mtg_zeta.serve [--port 8000] [--images local|scryfall] [--no-browser]

# Flatten it into one self-contained HTML file
python -m mtg_zeta.build_site [--images scryfall|embedded|sidecar|local]
                              [--target standalone|artifact]

# Work out what a pack is worth -> data/ev.json, and a summary on stdout
python -m mtg_zeta.analyze_ev [--packs 500000] [--seed N]

# Draw the charts from it -> docs/charts/<theme>/
python -m mtg_zeta.plot_ev [--theme light|dark|both] [--format png|svg|both]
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
text instance can mix two.

**The pack.** The unopened pack is the official Secret Lair x MSCHF product
shot. `pack_art.png` is the master at 1044 × 1713 and 1.9 MB; `build_pack_art`
renders the copy the page loads, `web/pack.webp` at 800 px and ~80 KB — the
pack paints at 366 CSS px, so that covers a 2× display with room to spare.
Quality is set above the card art's, because the artwork is a photocopy and its
grain is the first thing a low setting smears away.

The `<img>` is the whole pack; it used to be a lockup built from about 200
lines of elements and CSS, all of which is now in the picture. Two details:
`.pack` carries the master's own `1044 / 1713` aspect ratio, so the box is the
right shape before the art arrives and nothing reflows when it does; and the
image is ~99% opaque with square corners, so the existing `box-shadow` still
traces the right silhouette and does not have to become a `drop-shadow` filter.

`build_site` inlines the artwork as a data URI in every bundle rather than
shipping it alongside. An artifact host serves no sibling files at all, and
even the sidecar build is better off without a round trip for the one image on
the opening screen. The tab icons ride along the same way.

**The tab icon.** A circle with a vertical gradient, white at the top and black
at the bottom, error-diffusion dithered to pure black and white — which is what
a photocopier does to a gradient, so the icon tells the same joke as the page
rather than being a smooth ramp that wandered in from another site.

`build_favicon` writes both tab sizes rather than one to be scaled, because
resampling a dither is exactly what destroys it: a 32 shrunk to 16 by the
browser arrives as flat grey. The fill is one bit deep but the file is not —
the circle's edge lives in an anti-aliased alpha channel, so the silhouette
stays round while the interior stays rough. A hard-edged circular mask would
put stair steps around the rim at the size they are most visible.

The rim is the one thing the brief did not ask for. The top of the gradient is
white, so on a light tab bar a bare circle loses its own outline and reads as a
half circle floating in the tab. `--ring 0` renders it without.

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

**Which to use.** `scryfall` is what zetaset.site runs (see
[Deploying](#deploying)): one file built from the standard library alone, so
the build needs no image downloads. `sidecar` serves the art from your own
host instead — the page loads in 110 KB and a visitor pulls only the ~30 KB
cards a pack actually deals — at the cost of the 141 MB `download_images` step
before every build. Because its art is a sibling directory, the whole
`dist/site/` folder is the deployable unit.

`embedded` is what you reach for where external *and* sibling files are blocked
— an artifact host, or an email attachment. It is the only variant that renders
with the network cut entirely, and it pays for that by making the browser pull
all 363 cards (9.2 MB gzipped) before the pack is clickable.

`sidecar` and `local` both resolve art against sibling files, so neither can be
combined with `--target artifact`; the build refuses the pair rather than
writing a page whose every card 404s.

### Deploying

zetaset.site is the `mtgzeta` Cloudflare Worker, serving `dist/site/` as static
assets ([wrangler.jsonc](wrangler.jsonc)). Workers Builds watches `main`: every
push runs

```sh
python3 -m mtg_zeta.build_site --images scryfall --out dist/site/index.html
npx wrangler deploy
```

To deploy by hand, run the same two commands after `npx wrangler login`.

### Price updates

`python -m mtg_zeta.update_prices` refreshes every price in `data/cards.json`
from Scryfall and leaves the file untouched if nothing moved. The
[Update prices](.github/workflows/update-prices.yml) workflow runs it daily
(or on demand from the Actions tab) and opens a PR from
`automated/price-update`, described with what changed; merging it deploys.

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
  build_pack_art.py   pack_art.png -> web/pack.webp
  build_favicon.py    the dithered tab icon -> web/favicon-*.png
  serve.py            local server for the simulator
  build_site.py       flatten web/ into one shippable page -> dist/
  analyze_ev.py       expected value + pack distribution -> data/ev.json
  plot_ev.py          the chart plates -> docs/charts/<theme>/
web/
  index.html          the simulator
  style.css           themes, the paper, the font system, the animations
  app.js              pack simulation, rendering, image source, theme switch
  pack.webp           the pack shot, rendered from the master below
  favicon-16.png      tab icon, both sizes rendered rather than scaled
  favicon-32.png
data/cards.json       the card database
pack_art.png          official pack shot, the master build_pack_art reads
data/ev.json          every number the charts are drawn from
docs/charts/light/    the plates, warm stock
docs/charts/dark/     the same plates, negative
dist/                 build_site output (gitignored)
  site/               what wrangler deploys: index.html (+ images/ for sidecar)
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

## Expected value

`analyze_ev` answers two different questions with two different methods, and
`plot_ev` draws the result. Everything below is at market prices, non-foil,
scraped 2026-09-01.

**The mean is exact.** Each slot contributes its count times the
rarity-weighted mean of the pools it draws from, and the pack is the sum of its
slots. The no-duplicates rule does not disturb this: rejection sampling leaves
every card in a pool equally likely to fill a given slot, so the marginal stays
uniform and linearity of expectation carries the rest. No sampling error, no
seed.

**Everything else is simulated** — 500,000 packs dealt through the same
procedure `app.js` runs, so the distribution below is the shipped simulator's.

### A pack is worth $32.50 and most packs are not

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/pack-value-distribution.png">
  <img alt="Histogram of 500,000 simulated pack values, with the median at $24.76 and the mean at $32.50" src="docs/charts/light/pack-value-distribution.png">
</picture>

| | |
| --- | --- |
| Expected value | **$32.50** (exact) |
| Median pack | $24.76 |
| Middle half | $16.26 to $38.77 |
| Below the mean | 66% of packs |
| Top 1% | $165.20 and up |
| Best of 500,000 | $227.44 |

The distribution is lumpy rather than smooth because it is really a mixture
over *which* rare or mythic the pack opened. The bar on the right collects
every pack worth $150 or more: 2.76% of them, which is almost exactly the
2.75% chance of pulling one named mythic. Above $100 the question stops being
"how did the pack do" and becomes "did you hit Chrome Mox".

### Where the money is

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/value-by-slot.png">
  <img alt="Bar chart of each pack slot's contribution: the rare/mythic slot is $21.70 of $32.50" src="docs/charts/light/value-by-slot.png">
</picture>

Six of the seven cards carry a third of the value between them. The wildcard is
a rare or better only 10% of the time, so most of the time it is a fourth
common.

| Slot | Cards | EV | Share |
| --- | --- | --- | --- |
| Common | 3 | $2.26 | 7% |
| Uncommon | 2 | $5.14 | 16% |
| Rare / mythic | 1 | $21.70 | 67% |
| Wildcard | 1 | $3.39 | 10% |

### The odds you get your money back

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/break-even-odds.png">
  <img alt="Curve of the share of packs worth at least a given amount, falling from 100% to under 5% by $75" src="docs/charts/light/break-even-odds.png">
</picture>

No Zeta-scoped price has appeared yet, so read this against whatever a pack
actually costs. 63% of packs clear $20, 34% clear the $32.50 mean, 16% clear
$50. Past $75 the curve flattens hard, because nearly every pack above $100 is
the same pack.

### The pools

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/price-by-rarity.png">
  <img alt="Every one of the 121 cards plotted by price on a log scale, one row per rarity" src="docs/charts/light/price-by-rarity.png">
</picture>

| Rarity | n | Median | Mean | Max | One named card is in |
| --- | --- | --- | --- | --- | --- |
| Common | 52 | $0.30 | $0.75 | $5.17 (Gut Shot) | 6.92% of packs |
| Uncommon | 39 | $1.18 | $2.57 | $11.04 (Clown Car) | 5.90% |
| Rare | 20 | $9.79 | $14.09 | $50.51 (Mycosynth Golem) | 4.12% |
| Mythic | 10 | $29.66 | $44.53 | $153.54 (Chrome Mox) | 2.75% |

The pools overlap — the best common beats a third of the uncommons, and the
cheapest mythic is worth less than the best rare — and every one of them is
dragged right by its own top card.

That last column is the surprise. In a 121-card set the pools are small enough
that a named mythic is only 2.5x rarer per pack than a named common. The
rarity gap that matters here is price, not scarcity: mythics cost 59x the
average common.

### Eleven cards carry half the value

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/top-contributors.png">
  <img alt="The twelve cards contributing the most expected value per pack, led by Chrome Mox at $4.22" src="docs/charts/light/top-contributors.png">
</picture>

Price times pull rate is the dollars per pack a card is personally responsible
for. Chrome Mox alone is 13% of the pack's expected value; the top ten are 49%;
11 of the 121 cards carry half of it. Gini across the set's expected
contribution is 0.71.

### Other readings

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/value-by-colour.png">
  <img alt="Bar chart of expected value by colour: colorless is $18.17 of $32.50" src="docs/charts/light/value-by-colour.png">
</picture>

**The value is colourless.** Artifacts and lands are 28 of the 121 cards and
56% of the expected value — more than every coloured card in the set put
together.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/bulk-floor.png">
  <img alt="Pack EV recomputed with cheap cards written off: $22.23 survives a $10 floor" src="docs/charts/light/bulk-floor.png">
</picture>

**None of it is hiding in bulk.** Write off all 100 cards worth under $10 as
unsellable and $22.23 of the $32.50 still survives. The EV is not an artefact
of pricing commons at thirty cents.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/packs-to-complete.png">
  <img alt="Expected packs to complete each rarity: 122 packs for the whole 121-card set" src="docs/charts/light/packs-to-complete.png">
</picture>

**Collecting it by the pack is the expensive way.** About 122 packs to see all
121 cards, with the ten mythics the bottleneck at 107 on their own. At $19.92 a
pack that is $2,433 spent to end up with a set you could have bought outright,
as singles, for $867 — near enough three times the price. Chasing all 363
printings — every card in all three treatments — takes about 2,460 packs.

These waits are coupon-collector expectations: each named printing is its own
Poisson stream at its pull rate, and `E[T]` is the integral of
`1 - prod(1 - exp(-rate_i * t))`. Poissonising the pack count is an
approximation, but simulating the 121-card case lands at 121.6 packs against
the integral's 122.1.

### Caveats

- **Zeta-specific prices do not exist yet.** These are a proxy drawn from other
  printings of the same cards. See [Pricing](#pricing).
- **The treatments are priced at a zero premium.** 68% of packs contain at
  least one negative or colour-banded card and nothing here pays a cent for it,
  so if those carry a premium the real EV is above $32.50.
- **Nothing is netted out.** No marketplace fees, no shipping, and no discount
  for the time it takes to sell 121 different cards one at a time. A realised
  return is below every figure here.
- **The bear case.** On the cheapest-listing tier the same pack is worth
  $25.90, median $17.60. The gap is almost entirely the commons, which the low
  tier prices at a $0.01 median against $0.30 at market.
