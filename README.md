# Zeta Set Pack Simulator

Open simulated boosters of **Secret Lair x MSCHF: The Zeta Set**. 121 cards in
three photocopy treatments, 363 printings, 7-card packs, priced at what each
exact printing sells for and at the cheapest way to own the card. Live at
**[zetaset.site](https://zetaset.site)**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/simulator-dark.webp">
  <img alt="An opened Zeta booster: seven cards, each with its Zeta printing price and cheapest price, and the pack's two totals" src="docs/screenshots/simulator-light.webp">
</picture>

## At a glance

Scryfall prices as of **1 December 2026**, against a **$19.92** pack.

| | Zeta prices | Cheapest-printing prices |
| --- | --- | --- |
| Expected value | **$42.43** | **$21.90** |
| Median pack | $31.63 | $14.35 |
| Packs worth $20 or more | 75% | 30% |
| Top 1% of packs | $198 and up | $158 and up |

*Zeta prices* are what the exact printing you pulled sells for, so a negative
or banding card is worth its own price. *Cheapest-printing prices* are the
lowest price for the same card in any tournament-legal printing. [See how pricing works](#how-pricing-works).

## Expected value

`analyze_ev` answers two kinds of question with two methods, and `plot_ev`
draws the result:

- **The mean is exact.** Each slot contributes its count times the
  rarity-weighted mean of the pools it draws from. The treatment roll is
  independent of the card, so each card enters its pool at its
  treatment-weighted average price, and the no-duplicates rule leaves every
  card in a pool equally likely to fill a slot. No sampling error, no seed.
- **Everything else is simulated**. 500,000 packs dealt through the same
  procedure `app.js` runs, each card priced as the treatment it rolled.

Everything below is at Zeta prices unless it says otherwise.

### What a pack is worth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/pack-value-distribution.png">
  <img alt="Histogram of 500,000 simulated pack values at Zeta prices, median $31.63 and mean $42.43, with the cheapest-price distribution outlined well to its left" src="docs/charts/light/pack-value-distribution.png">
</picture>

| | |
| --- | --- |
| Expected value | **$42.43** (exact) |
| Median pack | $31.63 |
| Middle half | $19.97 to $49.06 |
| Below the mean | 67% of packs |
| Top 1% | $198.00 and up |
| Best of 500,000 | $560.12 |

At cheapest-printing prices the same packs have a middle half of $9.87 to
$23.95: about half of a Zeta pack's value is the premium on the Zeta printings
themselves.

### Where the money is

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/value-by-slot.png">
  <img alt="Each pack slot's contribution: the rare/mythic slot is $19.77 of $42.43" src="docs/charts/light/value-by-slot.png">
</picture>

| Slot | Cards | EV | Share |
| --- | --- | --- | --- |
| Common | 3 | $8.73 | 21% |
| Uncommon | 2 | $8.88 | 21% |
| Rare / mythic | 1 | $19.77 | 47% |
| Wildcard | 1 | $5.05 | 12% |

At cheapest prices the rare slot is 68% and the commons 9%. The commons and
uncommons pull their weight here because of the treatments.

### The treatments are the jackpot

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/treatment-premium.png">
  <img alt="Median price of the negative and color banding printings as a multiple of the standard: 5.6x and 12.8x overall, up to 16.6x for banding commons and uncommons" src="docs/charts/light/treatment-premium.png">
</picture>

The median negative printing sells for **5.6×** its standard version and the
median color-banding printing for **12.8×**. The premium is largest where the
plain card is cheapest — banding commons and uncommons run at 16.6× — and
smallest on mythics, where the plain card is already expensive.

Negative and banding cards are 15% of what you pull and **$19.24 of the
$42.43** a pack is worth. The same pack with every card the plain photocopy
would be worth $27.28. 68% of packs hold at least one of them.

### Zeta printing vs the cheapest copy

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/zeta-vs-cheapest.png">
  <img alt="Scatter of each card's standard Zeta printing price against its cheapest legal printing elsewhere; 43 of 121 cards fall below the diagonal" src="docs/charts/light/zeta-vs-cheapest.png">
</picture>

For **43 of the 121 cards** the plain Zeta printing is the cheapest legal copy
there is. The median Zeta printing costs 1.32× the cheapest copy from any other
set, and cheap commons carry the biggest markups, while the expensive cards sit on
or under the diagonal.

### The odds you get your money back

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/break-even-odds.png">
  <img alt="Share of packs worth at least a given amount: 75% clear the $19.92 pack price at Zeta prices, 30% at cheapest prices" src="docs/charts/light/break-even-odds.png">
</picture>

At Zeta prices 75% of packs hold at least $20 of cards, 24% clear $50 and 6%
clear $100. To someone who only wants to play the cards, 30% do.

### The pools

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/price-by-rarity.png">
  <img alt="Every one of the 121 cards plotted by its average pull value on a log scale, one row per rarity" src="docs/charts/light/price-by-rarity.png">
</picture>

A card's value here is one pull of it, averaged over the treatment it might
roll.

| Rarity | n | Median | Mean | Max | One named card is in |
| --- | --- | --- | --- | --- | --- |
| Common | 52 | $2.16 | $2.91 | $11.21 (Arcane Signet) | 6.92% of packs |
| Uncommon | 39 | $3.32 | $4.44 | $14.10 (Sol Ring) | 5.90% |
| Rare | 20 | $9.85 | $11.54 | $35.00 (Sensei's Divining Top) | 4.12% |
| Mythic | 10 | $31.29 | $44.43 | $170.70 (Chrome Mox) | 2.75% |

In a 121-card set the pools are small enough that a named mythic is only 2.5×
rarer per pack than a named common. The gap that matters is price.

### The printings that carry the pack

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/top-contributors.png">
  <img alt="The twelve printings contributing the most expected value per pack, led by the standard Chrome Mox at $3.53" src="docs/charts/light/top-contributors.png">
</picture>

Price times pull rate is the dollars per pack a printing is responsible for.
The standard Chrome Mox alone is 8% of the expected value and the top ten
printings 27%; it takes 43 of the 363 printings to reach half. 

### Other readings

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/value-by-colour.png">
  <img alt="Expected value by colour: 28 colorless cards carry $19.23, 45% of $42.43" src="docs/charts/light/value-by-colour.png">
</picture>

**Colourless carries the set.** Artifacts and lands are 28 of the 121 cards and
45% of the expected value, more than the next four colours together.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/bulk-floor.png">
  <img alt="Pack EV with cheap printings written off: $27.70 survives a $10 floor" src="docs/charts/light/bulk-floor.png">
</picture>

**Little of it is bulk.** Write off all 203 printings worth under $10 and $27.70
of the $42.43 survives.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/dark/packs-to-complete.png">
  <img alt="Expected packs to complete each rarity: 122 packs for the whole 121-card set" src="docs/charts/light/packs-to-complete.png">
</picture>

**Collecting it by the pack is, as expected, expensive.** About 122 packs, costing $2,433, 
to see all 121 cards, with the ten mythics the bottleneck at 107. One of every
card costs $702 as standard Zeta singles, or $604 as the cheapest legal copies.
All 363 printings take about 2,460 packs. These waits are coupon-collector
expectations: each printing is its own Poisson stream at its pull rate, and
`E[T]` is the integral of `1 - prod(1 - exp(-rate_i * t))`.

### Caveats

- **A snapshot.** Prices refresh daily on the site; the figures here are from
  1 December 2026 and move when `analyze_ev` and `plot_ev` are re-run.
- **Eleven printings have no Zeta price yet**, ten of them banding. They are
  valued at their card's cheapest price, which adds $0.46 to the EV and almost
  certainly understates them.
- **Nothing is netted out.** No marketplace fees, no shipping, no discount for
  the time it takes to sell 121 different cards. A realised return is below
  every figure here.
- **Market prices on a thin market.** Scryfall's prices are TCGplayer market
  prices, and many Zeta printings have traded only a handful of times.

## How pricing works

Every price comes from [Scryfall](https://scryfall.com), whose `usd`,
`usd_foil` and `usd_etched` are TCGplayer market prices.

- **Zeta printing** — what that exact printing sells for: Scryfall's price for
  the SLZ collector number you pulled. Printings that have not traded show
  *No price available*, and a total that leaves one out is marked with `*`.
- **Cheapest** — the lowest price for the card in any finish across every
  tournament-legal paper printing, Zeta's own included. 
- **The "?"** next to a cheapest price appears when the cheapest copy is a Zeta
  printing, and names the cheapest printing from any other set.

`python -m mtg_zeta.update_prices` refreshes all of it, and the
[Update prices](.github/workflows/update-prices.yml) workflow runs it daily and
opens a PR describing what moved. See [Price updates](#price-updates).

## The simulator

Click the pack and it tears, slides off, and deals its seven cards in pack
order. Each card shows its slot, rarity, treatment, Zeta printing price and
cheapest price, and the pack's total on both. Below the ledger, **stats from
this session** track packs opened, average and best packs, treatment counts
against the published rates, and every card pulled, sortable by recency,
cheapest price, Zeta price or name. The **i** in the corner explains the prices
and lists the odds and the date the prices are from.

### Pack structure

| Slot | Count | Pool |
| --- | --- | --- |
| Common | 3 | 52 commons |
| Uncommon | 2 | 39 uncommons |
| Rare or mythic | 1 | rare 75% / mythic 25% |
| Wildcard | 1 | common 60% / uncommon 30% / rare 7.5% / mythic 2.5% |

Every card exists in all three treatments, rolled per card:

| Treatment | Rate | Collector numbers | Look |
| --- | --- | --- | --- |
| Standard | 85% | 1–121 | Classic black-and-white photocopy |
| Negative | 10% | 122–242 | Inverted colours |
| Color banding | 5% | 243–363 | Jittery cyan/magenta/yellow bands |

Scryfall carries no metadata distinguishing the treatments, but the collector
numbers fall into three clean blocks of 121, so treatment is
`(collector_number - 1) // 121`. Scryfall also lists 17 SLZ bonus cards
(#364–380) that never appear in packs; they are left out.

A card never appears twice in the same pack. All the odds come from
`data/cards.json`, and simulating 300,000 packs through the shipped code
reproduces the published rates:

| | Simulated | Published |
| --- | --- | --- |
| Rare slot | rare 74.97% / mythic 25.03% | 75 / 25 |
| Wildcard | 60.00 / 29.96 / 7.56 / 2.48 | 60 / 30 / 7.5 / 2.5 |
| Treatments | 85.01 / 9.99 / 5.00 | 85 / 10 / 5 |

## Running it locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

```powershell
# Open the simulator (append #open to land on an opened pack)
python -m mtg_zeta.serve [--port 8000] [--images local|scryfall] [--no-browser]

# Refresh every price in data/cards.json from Scryfall
python -m mtg_zeta.update_prices [--dry-run] [--summary changes.md]

# Rebuild data/cards.json from scratch, prices included (--refresh re-downloads)
python -m mtg_zeta.build_database [--refresh]

# Work out what a pack is worth -> data/ev.json, and a summary on stdout
python -m mtg_zeta.analyze_ev [--packs 500000] [--seed N]

# Draw the charts from it -> docs/charts/<theme>/
python -m mtg_zeta.plot_ev [--theme light|dark|both] [--format png|svg|both]

# Download the 363 card images into images/<treatment>/ (optional, see below)
python -m mtg_zeta.download_images [--size png] [--treatment negative] [--force]

# Flatten the page into one self-contained HTML file
python -m mtg_zeta.build_site [--images scryfall|embedded|sidecar|local]
                              [--target standalone|artifact]

# Re-render web/pack.webp, or redraw the tab icons
python -m mtg_zeta.build_pack_art [--width 800] [--quality 82] [--force]
python -m mtg_zeta.build_favicon [--ring 0.05] [--force]
```

`web/` is served from the project root because it reads `data/cards.json`, so
it has to go over HTTP;`fetch()` is blocked under `file://`. A `build_site`
bundle has nothing to fetch and opens straight off the filesystem.

**Card art.** `--images local` (the default) reads
`images/<treatment>/<scryfall-id>.png`, which needs `download_images` first
(~141 MB). `--images scryfall` links straight to `cards.scryfall.io` and needs
nothing but a network. It is passed to the page as `?images=`, so it can be
flipped in the address bar.

## Building and deploying

`build_site` flattens `web/` and the database into one page, trimmed to the
fields the page reads:

| `--images` | Card art |
| --- | --- |
| `scryfall` | linked from Scryfall's CDN |
| `embedded` | all 363 printings inlined as 300 px WebP (~12 MB); works with no network |
| `sidecar` | the same WebP written beside the page in `images/`, ~9.5 MB |
| `local` | relative to the full-size PNG `images/` tree from `download_images` |

`--target artifact` writes only the page content, for a host that supplies its
own `<!doctype>`, `<head>` and `<body>`; it refuses `sidecar` and `local`, whose
art would 404 there.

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

The [Update prices](.github/workflows/update-prices.yml) workflow runs
`update_prices` daily at 15:17 UTC, or on demand from the Actions tab. When any
price moved it opens, or refreshes, a PR from `automated/price-update`,
described with the count of changes, newly priced printings and the biggest
moves; merging it deploys. The updater refuses to write if fewer than 80% of
printings come back priced, so a bad Scryfall response fails the run rather
than opening a PR.

## Data sources

| Source | Provides |
| --- | --- |
| [Scryfall](https://scryfall.com/sets/slz) | all 363 printings: identity, rarity, collector numbers, images, and every price |
| [draftsim.com](https://draftsim.com/mtg-spoilers/the-zeta-set/) | an independent rarity cross-check |
| Wizards' product page | booster composition and treatment rates (in `config.py`) |

`build_database` fails loudly if the set drifts from what is expected: 363
prints, 121 distinct cards, rarity counts of 52/39/20/10, collector numbers
covering 1–363 exactly, and one printing per treatment per card.

## Project layout

```text
mtg_zeta/
  config.py           paths, set constants, treatments, pack slots, legality rules
  scryfall.py         Scryfall API client: SLZ printings, every printing of a card
  fetch.py            HTTP with an on-disk cache under data/raw/
  parsers.py          the draftsim page parser
  build_database.py   join + validate -> data/cards.json
  update_prices.py    Scryfall prices -> data/cards.json, plus a change summary
  download_images.py  resumable image downloader -> images/<treatment>/
  build_pack_art.py   pack_art.png -> web/pack.webp
  build_favicon.py    the dithered tab icon -> web/favicon-*.png
  serve.py            local server for the simulator
  build_site.py       flatten web/ into one shippable page -> dist/
  analyze_ev.py       expected value + pack distribution -> data/ev.json
  plot_ev.py          the charts -> docs/charts/<theme>/
web/                  the simulator: index.html, style.css, app.js, pack art, icons
data/cards.json       the card database
data/ev.json          every number the charts are drawn from
docs/charts/          the charts, light and dark
docs/screenshots/     the screenshots above
docs/DESIGN.md        design notes for the page
pack_art.png          official pack shot, the master build_pack_art reads
wrangler.jsonc        the Cloudflare Worker
.github/workflows/    the daily price update
```

Each card record carries its identity, its cheapest prices, and a `printings`
map:

```json
{
  "name": "Chrome Mox", "rarity": "mythic",
  "cheapest": { "price_usd": 150.97, "set_name": "The Zeta Set", "collector_number": "98", "zeta": true, "...": "..." },
  "cheapest_other": { "price_usd": 152.9, "set_name": "Eternal Masters", "collector_number": "219", "zeta": false, "...": "..." },
  "printings": {
    "standard": { "collector_number": 98, "price_usd": 150.97, "scryfall_id": "...", "image_urls": { "...": "..." } },
    "negative": { "collector_number": 219, "price_usd": 348.28, "...": "..." },
    "banding":  { "collector_number": 340, "price_usd": null, "...": "..." }
  }
}
```
