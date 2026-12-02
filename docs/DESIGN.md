# Design notes

How the simulator page looks the way it does, and the details that are easy to
get wrong. For what it does and how to run it, see the [README](../README.md).

Hard edges, crumpled stock, and a deliberately clashing typeface per text
instance drawn from Arial, Cambria, Helvetica, Times New Roman, Open Sans and
Garamond in regular and bold. Each element uses exactly one family; the `f-*`
utility classes in `style.css` are the only way a font is applied, so no single
text instance can mix two.

## The pack

The unopened pack is the official Secret Lair x MSCHF product shot.
`pack_art.png` is the master at 1044 × 1713 and 1.9 MB; `build_pack_art`
renders the copy the page loads, `web/pack.webp` at 800 px and ~80 KB — the
pack paints at 366 CSS px, so that covers a 2× display with room to spare.
Quality is set above the card art's, because the artwork is a photocopy and its
grain is the first thing a low setting smears away.

`.pack` carries the master's own `1044 / 1713` aspect ratio, so the box is the
right shape before the art arrives and nothing reflows when it does. The image
is ~99% opaque with square corners, so a plain `box-shadow` traces the right
silhouette without becoming a `drop-shadow` filter.

`build_site` inlines the artwork as a data URI in every bundle rather than
shipping it alongside: an artifact host serves no sibling files at all, and
even the sidecar build is better off without a round trip for the one image on
the opening screen. The tab icons ride along the same way.

## The tab icon

A circle with a vertical gradient, white at the top and black at the bottom,
error-diffusion dithered to pure black and white — which is what a photocopier
does to a gradient, so the icon tells the same joke as the page.

`build_favicon` writes both tab sizes rather than one to be scaled, because
resampling a dither is exactly what destroys it: a 32 shrunk to 16 by the
browser arrives as flat grey. The fill is one bit deep but the file is not —
the circle's edge lives in an anti-aliased alpha channel, so the silhouette
stays round while the interior stays rough.

The rim is the one thing the brief did not ask for. The top of the gradient is
white, so on a light tab bar a bare circle loses its outline and reads as a half
circle floating in the tab. `--ring 0` renders it without.

## The masthead

The title re-sets itself every time a pack is opened, and it draws from a wider
set than the rest of the page — 18 families: the six above plus Comic Sans,
Courier, Trebuchet, Verdana, Papyrus, Palatino, Brush Script, Copperplate,
Franklin Gothic, Century Gothic, Rockwell and Consolas. Each *character* is
rolled separately: its own `<span>`, its own single `f-*` class, plus weight
(25%) and slant (10%) rolled independently on top. The one-family-per-instance
rule holds exactly as written — it is the instances that got smaller.

- No family lands twice in a row. Adjacent matches read as an accident rather
  than a choice, and it guarantees a reroll is always visible.
- Families that alias onto one installed face count as one for that rule.
  Helvetica next to Arial would look like a repeat on Windows, which ships no
  Helvetica. `TITLE_ALIASES` in `app.js` holds the two pairs that cannot be
  written out of their font stacks.
- Each word is a `white-space: nowrap` span. Bare per-character spans give the
  browser a break opportunity between every letter.
- The `<h1>` carries an `aria-label`, because a screen reader walking 32
  one-character elements would spell the title out letter by letter.

The title is two `.title-line` spans — "Magic the Gathering: Zeta Set" and
"by MSCHF" — that sit side by side on desktop and stack on phones. Stacked, the
first line takes the full width and the info button and theme switch drop to
sit beside the short second line, rather than reserving their width on both
sides of a line that cannot spare it.

## Light and dark

The switch writes `data-theme` on `<html>` and remembers the choice in
`localStorage`; with nothing stored the OS preference decides. Light is the
base palette in `:root` and dark is the override, so every colour is defined
outside any media query. An inline script in `<head>` applies a stored choice
before the first paint, so reloading never flashes the wrong theme.

## The paper

One generated tile serves both themes. Low-frequency `feTurbulence` is lit by
`feDiffuseLighting` to turn the noise into a height field, then an
`feComponentTransfer` linear stretch anchors flat paper at white: multiplied
under light it darkens only the creases, and the same tile inverted and
screened under dark lifts them. Two details matter:

- The filter is forced to `color-interpolation-filters="sRGB"`. In the default
  linearRGB an inversion lands near 25% grey rather than black, and the dark
  theme washes out to a flat slab.
- Without the linear stretch the lit noise spans about 3 levels out of 255. It
  *looks* like a texture in isolation and reads as a uniform dim once composited.

The fine toner speckle over the page is a separate, much higher-frequency tile,
desaturated because `feTurbulence` emits RGB noise and would otherwise tint the
paper pink and green. The page's background gradient is `no-repeat`: its tile
is one screen tall, and the stats section makes the page several.

## Prices on a card

Each caption stacks its prices under small uppercase labels — **Zeta printing**,
then **Cheapest** — rather than label and value side by side. Side by side,
"ZETA PRINTING $348.28" needs ~145 px and cards shrink to 104 px, so captions
would wrap wherever each one overflowed; stacked, all seven break the same way.

When the pulled printing is itself the cheapest, the Cheapest line becomes a
"Cheapest printing" callout in the rare gold, tracked a touch tighter than the
labels so it and its "?" fit a 104 px card.

## The "?" tooltip

It only appears when the cheapest copy is a Zeta printing — otherwise the
cheapest non-Zeta printing it would name is the price already shown. One shared
`#tip` element lives on `<body>`, `position: fixed`, rather than inside the
card: the card row scrolls sideways and clips anything that pokes out, and a
tilted card's transform would become the containing block for a fixed child.

Hover and keyboard focus show it; a click or tap pins it open, which is the
only way in on a touch screen. A tap elsewhere, Escape, or a scroll closes it.
The "?" draws at ~13 px but takes taps across ~29 px through an inset
`::before`.

## Session stats

Always shown under the ledger and redrawn after every pack; the "stats" arrow
only scrolls to it. The grid reuses the dealt cards' own markup, labelled by
pack rather than slot, with each card keeping the tilt it was dealt with, and
its images load lazily since a long session runs to hundreds of cards.
