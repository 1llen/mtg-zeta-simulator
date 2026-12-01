/* =========================================================================
   The Zeta Set — booster simulator
   Pack composition, rarity odds and treatment rates all come from
   data/cards.json, which build_database.py writes from the published sources.
   Nothing about the odds is hard-coded here.
   ========================================================================= */

/* --- how this copy of the page is wired up ------------------------------
   A build can bake its choices into window.ZETA_CONFIG (and, for the fully
   self-contained bundle, window.ZETA_DATA / window.ZETA_IMAGES). Nothing here
   requires them: served from a checkout, the defaults read data/cards.json and
   the images/ tree exactly as before.

   Image source resolution, first match wins:
     1. ?images= in the URL            -- what serve.py --images passes through
     2. window.ZETA_CONFIG.imageSource -- what a build baked in
     3. "local"
   ...........................................................................
     local     images/<treatment>/<scryfall-id>.png, from disk
     scryfall  printings[t].image_urls[size], straight off Scryfall's CDN
     embedded  window.ZETA_IMAGES[<scryfall-id>], data URIs in the bundle
   ----------------------------------------------------------------------- */

const CONFIG = window.ZETA_CONFIG || {};
const PARAMS = new URLSearchParams(location.search);

const SOURCES = ["local", "scryfall", "embedded"];
const DATA_URL = CONFIG.dataUrl || "../data/cards.json";
const IMAGE_BASE = CONFIG.localBase || "../images";

let imageSource = PARAMS.get("images") || CONFIG.imageSource || "local";
let remoteSize = PARAMS.get("size") || CONFIG.remoteSize || "normal";

if (!SOURCES.includes(imageSource)) {
	console.warn(`unknown image source "${imageSource}", falling back to local`);
	imageSource = "local";
}
if (imageSource === "embedded" && !window.ZETA_IMAGES) {
	console.warn("no embedded images in this build, falling back to scryfall");
	imageSource = "scryfall";
}

const el = {
	theme: document.getElementById("theme"),
	kicker: document.getElementById("kicker"),
	info: document.getElementById("info"),
	infoOpen: document.getElementById("info-open"),
	infoClose: document.getElementById("info-close"),
	odds: document.getElementById("odds"),
	prices: document.getElementById("prices"),
	stage: document.getElementById("stage"),
	pack: document.getElementById("pack"),
	hint: document.getElementById("hint"),
	reveal: document.getElementById("reveal"),
	row: document.getElementById("row"),
	totalExact: document.getElementById("total-exact"),
	totalCheapest: document.getElementById("total-cheapest"),
	note: document.getElementById("note"),
	tip: document.getElementById("tip"),
	run: document.getElementById("run"),
	again: document.getElementById("again"),
	reset: document.getElementById("reset"),
	status: document.getElementById("status"),
	statsToggle: document.getElementById("stats-toggle"),
	stats: document.getElementById("stats"),
	statsGrid: document.getElementById("stats-grid"),
	statsNote: document.getElementById("stats-note"),
	pulls: document.getElementById("pulls"),
	sortButtons: document.querySelectorAll(".sort-btn"),
};

let db = null;
let pools = {};
let opening = false;

/* Every pack opened this visit, in order: { number, pulls, exact, cheapest },
   where exact and cheapest are totalOf() results. The ledger line and the
   stats section are both derived from this, so they can't disagree. */
const session = { packs: [] };
let sortBy = "recent";

/* --- light / dark ------------------------------------------------------
   The choice lives in localStorage and is written to <html data-theme>; with
   nothing stored the attribute stays off and the OS preference decides, which
   is what the CSS media query is there for. A matching inline script in the
   document head applies the stored value before first paint, so switching
   never flashes the other theme on reload. */

const THEME_KEY = "zeta-theme";
const prefersDark = window.matchMedia("(prefers-color-scheme: dark)");

/** The choice, or null for "follow the OS". Storage is a cache of this, not
    the other way round: a browser that refuses to persist (private windows,
    blocked site data) still switches normally for the length of the visit. */
let chosen = readChosen();

function readChosen() {
	try {
		const value = localStorage.getItem(THEME_KEY);
		return value === "light" || value === "dark" ? value : null;
	} catch (err) {
		return null;
	}
}

const effectiveTheme = () => chosen || (prefersDark.matches ? "dark" : "light");

function paintTheme() {
	if (chosen) document.documentElement.setAttribute("data-theme", chosen);
	else document.documentElement.removeAttribute("data-theme");

	const dark = effectiveTheme() === "dark";
	el.theme.setAttribute("aria-checked", String(dark));
	el.theme.setAttribute(
		"aria-label",
		dark ? "Switch to light mode" : "Switch to dark mode",
	);
}

function toggleTheme() {
	chosen = effectiveTheme() === "dark" ? "light" : "dark";
	try {
		localStorage.setItem(THEME_KEY, chosen);
	} catch (err) {
		/* Not persistable here; `chosen` still carries it for this visit. */
	}
	paintTheme();
}

// Only meaningful while nothing is stored, but harmless once something is.
prefersDark.addEventListener("change", paintTheme);

/* ----------------------------------------------------------------------- */

/* --- the masthead's typeface -------------------------------------------
   The page's rule is one family per text instance, never two at once -- not
   that a given instance keeps the same family forever. The masthead redraws
   itself each time a pack is opened: a family from the set, then weight and
   slant rolled independently on top, so bold italic turns up at the product
   of the two rates rather than needing a case of its own.

   Here every *character* is its own text instance. Each one gets a <span> with
   exactly one f-* class, so the rule holds as written -- it is the instances
   that got smaller, not the rule that bent. Three things this has to respect:

     - Words stay whole. Bare per-character spans let the browser break a line
       between any two letters, so each word is wrapped in a nowrap span and
       the spaces between them are left as real text nodes to break at.
     - The accessible name is set once on the <h1>. A screen reader walking 38
       one-character elements would spell the title out letter by letter.
     - No family twice in a row. Adjacent matches read as an accident rather
       than a choice, and excluding the previous pick is also what guarantees
       a reroll is always visible, the way the whole-title roll used to. */

const TITLE_FAMILIES = [
	"f-arial",
	"f-helvetica",
	"f-cambria",
	"f-times",
	"f-opensans",
	"f-garamond",
	"f-comic",
	"f-courier",
	"f-trebuchet",
	"f-verdana",
	"f-papyrus",
	"f-palatino",
	"f-brush",
	"f-copperplate",
	"f-franklin",
	"f-century",
	"f-rockwell",
	"f-consolas",
];

/* Families that can come out as the same installed face, which the roll has to
   treat as one -- it compares class names and cannot see what actually
   rendered, so without this two "different" families land side by side looking
   identical, exactly the accident the no-repeat rule exists to prevent.
   style.css keeps every other chain clear of this; these two are unavoidable. */
const TITLE_ALIASES = [
	["f-arial", "f-helvetica"],
	["f-cambria", "f-times"],
];

const aliasesOf = (family) =>
	TITLE_ALIASES.find((group) => group.includes(family)) ?? [family];

const TITLE_BOLD_CHANCE = 0.25;
const TITLE_ITALIC_CHANCE = 0.1;

/* Captured before the first reroll replaces the markup with spans, so it stays
   the one source of the string -- index.html still owns the wording. */
const TITLE_TEXT = el.kicker.textContent.trim();
el.kicker.setAttribute("aria-label", TITLE_TEXT);

function rerollTitleFont() {
	const frag = document.createDocumentFragment();
	let previous = null;

	TITLE_TEXT.split(" ").forEach((word, index) => {
		// Real spaces between the word spans, so lines still break here -- and
		// only here. They render in the <h1>'s own face, which is why the
		// markup keeps its f-* class: word spacing stays even across a roll.
		if (index) frag.append(" ");

		const wordSpan = document.createElement("span");
		wordSpan.className = "word";

		for (const char of word) {
			const blocked = previous ? aliasesOf(previous) : [];
			const choices = TITLE_FAMILIES.filter((f) => !blocked.includes(f));
			previous = choices[Math.floor(Math.random() * choices.length)];

			const span = document.createElement("span");
			span.className = `ch ${previous}`;
			// Rolled per character, like the family -- the ransom-note look is
			// the point. Drop these two lines to weight the whole title at once.
			if (Math.random() < TITLE_BOLD_CHANCE) span.classList.add("is-bold");
			if (Math.random() < TITLE_ITALIC_CHANCE) span.classList.add("is-italic");
			span.textContent = char;
			wordSpan.append(span);
		}

		frag.append(wordSpan);
	});

	el.kicker.replaceChildren(frag);
}

/* ----------------------------------------------------------------------- */

/* Two prices per pull, both Scryfall (TCGplayer market), from update_prices:
     exact     this exact Zeta printing -- null until a copy has sold
     cheapest  the cheapest tournament-legal printing of the card, any finish,
               Zeta's own included: what it costs to play the card
   card.cheapest_other is the same with Zeta left out, shown behind the "?".
   Null rather than 0 when there is no price, so money() can tell "no price"
   apart from "free" -- the arithmetic below coalesces its own. */
const exactOf = (pull) => pull.printing.price_usd ?? null;
const cheapestOf = (pull) => pull.card.cheapest?.price_usd ?? null;

/** True when the pulled printing is itself the cheapest way to own the card. */
function isCheapest(pull) {
	const exact = exactOf(pull);
	const cheapest = cheapestOf(pull);
	return exact != null && cheapest != null && exact <= cheapest;
}

/** Sum one price over a pack, counting the cards that had none. */
function totalOf(pulls, priceOf) {
	let total = 0;
	let missing = 0;
	for (const p of pulls) {
		const price = priceOf(p);
		if (price == null) missing += 1;
		else total += price;
	}
	return { total, missing };
}

const money = (n) =>
	n == null
		? "—"
		: "$" +
			n.toLocaleString("en-US", {
				minimumFractionDigits: 2,
				maximumFractionDigits: 2,
			});

/* --- loading ------------------------------------------------------------ */

async function load() {
	if (window.ZETA_DATA) {
		// The self-contained bundle inlines the database; no fetch to make.
		db = window.ZETA_DATA;
	} else {
		try {
			const res = await fetch(DATA_URL);
			if (!res.ok) throw new Error(`HTTP ${res.status}`);
			db = await res.json();
		} catch (err) {
			el.hint.classList.add("is-error");
			el.hint.textContent = el.status.textContent =
				"Could not load data/cards.json — serve the project root over HTTP " +
				"(python -m mtg_zeta.serve) rather than opening this file directly.";
			el.pack.disabled = true;
			return;
		}
	}

	// The database names the rendering it wants linked; an explicit ?size= or a
	// baked-in build setting still wins over it.
	if (!PARAMS.get("size") && !CONFIG.remoteSize && db.images?.remote_size) {
		remoteSize = db.images.remote_size;
	}

	pools = {};
	for (const card of db.cards) (pools[card.rarity] ||= []).push(card);

	el.status.textContent =
		`${db.set_size} cards · ${db.total_printings} printings · ` +
		`${db.pack.size}-card boosters`;
	el.odds.textContent = `${slotSentence()} · ${treatmentSentence()}`;

	const updated = db.prices_updated_at
		? new Date(db.prices_updated_at).toLocaleDateString("en-US", {
				year: "numeric",
				month: "long",
				day: "numeric",
			})
		: null;
	const art = {
		local: "card art from the local images/ tree",
		scryfall: "card art from Scryfall",
		embedded: "card art embedded in this page",
	}[imageSource];
	el.prices.textContent =
		"Prices: Scryfall (TCGplayer market, USD)" +
		(updated ? `, updated ${updated}` : "") +
		` · ${art}`;

	// Deep link straight to an opened pack, handy when tweaking the layout.
	if (location.hash === "#open") open();
}

/* --- the odds, in words -------------------------------------------------
   Read off db.pack.slots and db.treatments rather than written out, so the
   colophon cannot drift from the odds the simulation actually rolls. */

/** 7.5%, not 7.50%. */
const pct = (n) => `${Number((n * 100).toFixed(2))}%`;

/** "Rare / Mythic" -> "rare/mythic"; pluralised when the slot repeats. */
function slotName(slot) {
	const label = (slot.label || slot.name)
		.toLowerCase()
		.replace(/\s*\/\s*/g, "/");
	return slot.count > 1 ? `${label}s` : label;
}

/** How a slot's rarity is decided, parenthesised. Fixed slots say nothing. */
function slotOdds(slot) {
	const entries = Object.entries(slot.odds);
	if (entries.length < 2) return "";

	// A clean two-way split is how the published odds are written -- "3:1"
	// rather than "75% rare, 25% mythic".
	if (entries.length === 2) {
		const ratio = entries[0][1] / entries[1][1];
		const whole = Math.round(ratio);
		if (Math.abs(ratio - whole) < 1e-9 && whole > 1 && whole <= 10) {
			return ` (${whole}:1 odds)`;
		}
	}
	return ` (${entries.map(([rarity, p]) => `${pct(p)} ${rarity}`).join(", ")})`;
}

/** "3 commons, 2 uncommons, 1 rare/mythic (3:1 odds), and 1 wildcard (...)" */
function slotSentence() {
	const parts = db.pack.slots.map(
		(s) => `${s.count} ${slotName(s)}${slotOdds(s)}`,
	);
	const last = parts.pop();
	return parts.length ? `${parts.join(", ")}, and ${last}` : last;
}

/** "85% photocopy, 10% negative, 5% color banding" */
function treatmentSentence() {
	return Object.values(db.treatments)
		.map((t) => {
			// "Photocopy Negative" reads as "negative" next to "photocopy".
			const name = t.label.toLowerCase().replace(/^photocopy /, "");
			return `${pct(t.rate)} ${name}`;
		})
		.join(", ");
}

/* --- simulation --------------------------------------------------------- */

/** Pick a key from {key: probability}, normalising so it can't fall through. */
function weightedPick(odds) {
	const total = Object.values(odds).reduce((a, b) => a + b, 0);
	let roll = Math.random() * total;
	let last;
	for (const [key, weight] of Object.entries(odds)) {
		last = key;
		roll -= weight;
		if (roll <= 0) return key;
	}
	return last;
}

/** Roll a print treatment: standard 85%, negative 10%, banding 5%. */
function rollTreatment() {
	const odds = {};
	for (const [name, t] of Object.entries(db.treatments)) odds[name] = t.rate;
	return weightedPick(odds);
}

/**
 * Open one booster.
 * Slots are walked in the order the set lists them, which is also the order
 * the cards are laid out: 3 common, 2 uncommon, 1 rare/mythic, 1 wildcard.
 * A card can't appear twice in the same pack.
 */
function openPack() {
	const picked = [];
	const seen = new Set();

	for (const slot of db.pack.slots) {
		for (let i = 0; i < slot.count; i++) {
			const rarity = weightedPick(slot.odds);
			const pool = pools[rarity];

			// Redraw on a duplicate; bail out if the pool is somehow exhausted.
			let card = null;
			for (let attempt = 0; attempt < 40; attempt++) {
				const candidate = pool[Math.floor(Math.random() * pool.length)];
				if (!seen.has(candidate.oracle_id)) {
					card = candidate;
					break;
				}
			}
			if (!card) card = pool[Math.floor(Math.random() * pool.length)];
			seen.add(card.oracle_id);

			const treatment = rollTreatment();
			const label = slot.label || slot.name;
			picked.push({
				card,
				rarity,
				treatment,
				// Number the repeated slots so the caption doesn't just echo
				// the rarity line beneath it.
				slotLabel: slot.count > 1 ? `${label} ${i + 1}` : label,
				printing: card.printings[treatment],
				// Rolled once, so the card keeps its lean in the stats grid.
				tilt: `${(Math.random() * 3 - 1.5).toFixed(2)}deg`,
			});
		}
	}
	return picked;
}

/* --- rendering ---------------------------------------------------------- */

function imageFor(pull) {
	const printing = pull.printing;

	if (imageSource === "embedded") {
		const embedded = window.ZETA_IMAGES[printing.scryfall_id];
		// A partial bundle is still worth rendering: fall through to the CDN
		// for anything it left out rather than showing an empty frame.
		if (embedded) return embedded;
	}

	if (imageSource === "local") {
		return `${IMAGE_BASE}/${pull.treatment}/${printing.image_file}`;
	}

	const urls = printing.image_urls || {};
	return urls[remoteSize] || urls.normal || printing.image_url;
}

/** One card. Dealt into the row by default; `inGrid` builds the stats-grid
    copy instead, which skips the deal and is labelled by pack, not slot. */
function buildCard(pull, index, inGrid = false) {
	const wrap = document.createElement("figure");
	wrap.className = inGrid ? "card" : "card is-dealing";
	// A little hand-laid tilt so the row doesn't read as a spreadsheet. Widening
	// this past 1.5deg means widening the .row gap floor in style.css to match:
	// a tilted card's bottom corners carry its rarity and price out toward its
	// neighbours, and the gap is sized to absorb exactly this much lean.
	wrap.style.setProperty("--tilt", pull.tilt);
	// The stagger lives in CSS as an animation-delay, so no timers are needed
	// and nothing can leave a card behind if a callback is dropped.
	if (!inGrid) wrap.style.setProperty("--delay", `${120 + index * 105}ms`);

	const frame = document.createElement("div");
	frame.className = "card-frame";

	const img = document.createElement("img");
	img.src = imageFor(pull);
	img.alt = `${pull.card.name} — ${db.treatments[pull.treatment].label}`;
	// The grid can run to hundreds of cards; only fetch what scrolls into view.
	img.loading = inGrid ? "lazy" : "eager";
	img.decoding = "async";
	frame.appendChild(img);

	const meta = document.createElement("figcaption");
	meta.className = "card-meta";

	// Slot label, and the treatment badge when it isn't the plain photocopy.
	// The badge sits in the caption rather than over the art, where it would
	// cover the card's own title.
	const slotRow = document.createElement("span");
	slotRow.className = "slot-row";

	const slot = document.createElement("span");
	slot.className = "slot f-opensans";
	slot.textContent = inGrid ? `Pack ${pull.pack}` : pull.slotLabel;
	slotRow.appendChild(slot);

	if (pull.treatment !== "standard") {
		const flag = document.createElement("span");
		// One font per instance: the flag is Helvetica bold and nothing else.
		flag.className = `flag ${pull.treatment} f-helvetica-b`;
		flag.textContent = pull.treatment === "negative" ? "Negative" : "Banding";
		slotRow.appendChild(flag);
	}

	const name = document.createElement("span");
	name.className = "name f-cambria-b";
	name.textContent = pull.card.name;

	const rarity = document.createElement("span");
	rarity.className = `rarity ${pull.rarity} f-arial-b`;
	rarity.textContent = pull.rarity;

	meta.append(slotRow, name, rarity, exactRow(pull), cheapestRow(pull));
	wrap.append(frame, meta);

	return wrap;
}

function priceLabel(text) {
	const label = document.createElement("span");
	label.className = "price-label f-opensans";
	label.textContent = text;
	return label;
}

/** "ZETA PRINTING  $348.28", or "No price available" when nothing has sold. */
function exactRow(pull) {
	const row = document.createElement("span");
	row.className = "price-row";

	const exact = exactOf(pull);
	const value = document.createElement("span");
	if (exact == null) {
		value.className = "price is-missing f-times";
		value.textContent = "No price available";
	} else {
		value.className = "price f-times-b";
		value.textContent = money(exact);
	}

	row.append(priceLabel("Zeta printing"), value);
	return row;
}

/** "CHEAPEST  $150.97 (?)", or the note when this printing is the cheapest.
    The "?" only appears when the cheapest copy is a Zeta printing -- otherwise
    the cheapest non-Zeta printing it would name is this same price. */
function cheapestRow(pull) {
	const row = document.createElement("span");
	row.className = "price-row";

	const value = document.createElement("span");
	if (isCheapest(pull)) {
		value.className = "price-note f-opensans";
		value.textContent = "Cheapest printing!";
		row.append(value);
	} else {
		const cheapest = cheapestOf(pull);
		value.className =
			cheapest == null ? "price is-missing f-times" : "price f-times-b";
		value.textContent =
			cheapest == null ? "No price available" : money(cheapest);
		row.append(priceLabel("Cheapest"), value);
	}

	if (pull.card.cheapest?.zeta) value.append(tipButton(pull));
	return row;
}

/* --- the "?" behind the cheapest price ----------------------------------
   One shared #tip, position: fixed on <body>. It can't live inside the card:
   the row scrolls horizontally, so it clips anything that pokes out, and the
   card's tilt transform would become the containing block for a fixed child.
   Hover and keyboard focus show it; a click or tap pins it open, which is
   the only way in on a touch screen; a tap anywhere else, Escape, or a
   scroll closes it. */

let tipOwner = null;
let tipPinned = false;

function tipButton(pull) {
	const btn = document.createElement("button");
	btn.type = "button";
	btn.className = "tip-btn f-arial-b";
	btn.textContent = "?";
	btn.setAttribute("aria-label", "Cheapest printing outside the Zeta Set");
	btn.setAttribute("aria-expanded", "false");

	btn.addEventListener("pointerenter", (e) => {
		if (e.pointerType === "mouse") showTip(btn, pull);
	});
	btn.addEventListener("pointerleave", (e) => {
		if (e.pointerType === "mouse" && !tipPinned) hideTip();
	});
	btn.addEventListener("focus", () => {
		if (btn.matches(":focus-visible")) showTip(btn, pull);
	});
	btn.addEventListener("blur", hideTip);
	btn.addEventListener("click", () => {
		if (tipOwner === btn && tipPinned) {
			hideTip();
		} else {
			showTip(btn, pull);
			tipPinned = true;
		}
	});
	return btn;
}

function tipLine(className, text) {
	const span = document.createElement("span");
	span.className = className;
	span.textContent = text;
	return span;
}

/** "Eternal Masters #219", with the finish when it isn't plain non-foil. */
function printingName(p) {
	const finish = p.finish === "nonfoil" ? "" : ` · ${p.finish}`;
	return `${p.set_name} #${p.collector_number}${finish}`;
}

function fillTip(pull) {
	const lines = [];
	const cheapest = pull.card.cheapest;
	const other = pull.card.cheapest_other;

	// The cheapest line shows another Zeta printing's price -- say which, so a
	// negative pull showing the standard's price doesn't read as a mistake.
	if (cheapest?.zeta && !isCheapest(pull)) {
		const treatment = Object.entries(pull.card.printings).find(
			([, p]) => String(p.collector_number) === cheapest.collector_number,
		)?.[0];
		const label = treatment ? db.treatments[treatment].label : "Zeta";
		lines.push(
			tipLine("tip-label f-opensans", "Cheapest overall"),
			tipLine("tip-where f-helvetica", `The ${label} printing, #${cheapest.collector_number}`),
		);
	}

	lines.push(tipLine("tip-label f-opensans", "Cheapest outside the Zeta Set"));
	if (other) {
		lines.push(
			tipLine("tip-value f-times-b", money(other.price_usd)),
			tipLine("tip-where f-helvetica", printingName(other)),
		);
	} else {
		lines.push(tipLine("tip-where f-helvetica", "No price available"));
	}
	el.tip.replaceChildren(...lines);
}

function showTip(btn, pull) {
	if (tipOwner && tipOwner !== btn) tipOwner.setAttribute("aria-expanded", "false");
	tipOwner = btn;
	tipPinned = false;
	btn.setAttribute("aria-expanded", "true");
	btn.setAttribute("aria-describedby", "tip");
	fillTip(pull);
	el.tip.hidden = false;

	// Above the button, clamped to the viewport; below it if there's no room.
	const margin = 8;
	const b = btn.getBoundingClientRect();
	const t = el.tip.getBoundingClientRect();
	const left = Math.min(
		Math.max(margin, b.left + b.width / 2 - t.width / 2),
		window.innerWidth - t.width - margin,
	);
	let top = b.top - t.height - margin;
	if (top < margin) top = b.bottom + margin;
	el.tip.style.left = `${left}px`;
	el.tip.style.top = `${top}px`;
}

function hideTip() {
	if (!tipOwner) return;
	tipOwner.setAttribute("aria-expanded", "false");
	tipOwner.removeAttribute("aria-describedby");
	tipOwner = null;
	tipPinned = false;
	el.tip.hidden = true;
}

document.addEventListener("pointerdown", (e) => {
	if (tipOwner && !tipOwner.contains(e.target)) hideTip();
});
document.addEventListener("keydown", (e) => {
	if (e.key === "Escape") hideTip();
});
// Capture, so the row's own horizontal scroll counts too.
document.addEventListener("scroll", hideTip, true);
window.addEventListener("resize", hideTip);

/* --- ledger --------------------------------------------------------------
   A total with a card missing its price is a floor, not a total, so it
   carries an asterisk and the note under it says how many were left out. */

const starred = (amount, missing) => money(amount) + (missing ? "*" : "");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function missingNote(missing) {
	return missing
		? `* Leaves out ${plural(missing, "card")} with no price available.`
		: "";
}

/** File a dealt pack under the session, numbering it and its cards. */
function record(pulls) {
	const number = session.packs.length + 1;
	pulls.forEach((p, i) => {
		p.pack = number;
		p.slot = i;
	});
	const pack = {
		number,
		pulls,
		exact: totalOf(pulls, exactOf),
		cheapest: totalOf(pulls, cheapestOf),
	};
	session.packs.push(pack);
	return pack;
}

/** Everything the ledger line and the stats section report, in one pass. */
function summarise() {
	const packs = session.packs;
	const pulls = packs.flatMap((p) => p.pulls);
	const sum = (key, part) => packs.reduce((a, p) => a + p[key][part], 0);
	const count = (test) => pulls.filter(test).length;

	// Ranked on the Zeta total; a pack missing a price ranks on what it has.
	const byValue = [...packs].sort((a, b) => a.exact.total - b.exact.total);

	let best = null;
	for (const p of pulls) {
		const price = exactOf(p);
		if (price != null && (!best || price > exactOf(best))) best = p;
	}

	return {
		packs: packs.length,
		cards: pulls.length,
		exact: sum("exact", "total"),
		exactMissing: sum("exact", "missing"),
		cheapest: sum("cheapest", "total"),
		cheapestMissing: sum("cheapest", "missing"),
		lowest: byValue[0],
		highest: byValue[byValue.length - 1],
		best,
		negative: count((p) => p.treatment === "negative"),
		banding: count((p) => p.treatment === "banding"),
		rare: count((p) => p.rarity === "rare"),
		mythic: count((p) => p.rarity === "mythic"),
		unique: new Set(pulls.map((p) => p.card.oracle_id)).size,
		cheapestPulls: count(isCheapest),
	};
}

function renderLedger(pack) {
	const { exact, cheapest } = pack;
	el.totalExact.textContent = starred(exact.total, exact.missing);
	el.totalCheapest.textContent = starred(cheapest.total, cheapest.missing);
	el.note.textContent = missingNote(Math.max(exact.missing, cheapest.missing));

	const s = summarise();
	const n = s.packs;
	el.run.textContent =
		`${plural(n, "pack")} this session · ` +
		`average ${starred(s.exact / n, s.exactMissing)} Zeta, ` +
		`${starred(s.cheapest / n, s.cheapestMissing)} cheapest · ` +
		`${s.negative + s.banding} of ${s.cards} cards non-standard` +
		(s.best ? ` · best ${s.best.card.name} ${money(exactOf(s.best))}` : "");

	if (!el.stats.hidden) renderStats();
}

/* --- session stats -------------------------------------------------------
   Revealed by the arrow under the ledger, and redrawn after every pack while
   it is open. Tiles first, then every card pulled this visit. */

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function statTile(label, value, sub) {
	const tile = document.createElement("div");
	tile.className = "stat";
	const dt = document.createElement("dt");
	dt.className = "stat-label f-opensans";
	dt.textContent = label;
	const dd = document.createElement("dd");
	dd.className = "stat-value f-cambria-b";
	dd.textContent = value;
	const note = document.createElement("dd");
	note.className = "stat-sub f-garamond";
	note.textContent = sub;
	tile.append(dt, dd, note);
	return tile;
}

/** "4" over "4.8% of cards · 5% expected" */
function treatmentTile(label, count, s, treatment) {
	return statTile(
		label,
		String(count),
		`${pct(count / s.cards)} of cards · ${pct(db.treatments[treatment].rate)} expected`,
	);
}

function renderStats() {
	const s = summarise();
	if (!s.packs) return;
	const n = s.packs;
	const best = s.best;

	el.statsGrid.replaceChildren(
		statTile("Packs opened", String(n), plural(s.cards, "card")),
		statTile(
			"Average pack · Zeta",
			starred(s.exact / n, s.exactMissing),
			`${starred(s.exact, s.exactMissing)} in all`,
		),
		statTile(
			"Average pack · cheapest",
			starred(s.cheapest / n, s.cheapestMissing),
			`${starred(s.cheapest, s.cheapestMissing)} in all`,
		),
		statTile(
			"Cheapest pack",
			starred(s.lowest.exact.total, s.lowest.exact.missing),
			`Pack ${s.lowest.number} · Zeta prices`,
		),
		statTile(
			"Most expensive pack",
			starred(s.highest.exact.total, s.highest.exact.missing),
			`Pack ${s.highest.number} · Zeta prices`,
		),
		statTile(
			"Best pull",
			best ? best.card.name : "—",
			best
				? `${money(exactOf(best))} · ${db.treatments[best.treatment].label} · pack ${best.pack}`
				: "Nothing priced yet",
		),
		treatmentTile("Negative prints", s.negative, s, "negative"),
		treatmentTile("Color banding prints", s.banding, s, "banding"),
		statTile(
			"Rares · mythics",
			`${s.rare} · ${s.mythic}`,
			`${pct((s.rare + s.mythic) / s.cards)} of cards`,
		),
		statTile(
			"Unique cards",
			`${s.unique} of ${db.set_size}`,
			`${pct(s.unique / db.set_size)} of the set`,
		),
		statTile(
			"Cheapest printings pulled",
			String(s.cheapestPulls),
			"pulls that were already the card's cheapest printing",
		),
	);
	el.statsNote.textContent = missingNote(Math.max(s.exactMissing, s.cheapestMissing));
	renderPulls();
}

/* Most recent: newest pack first, each in the order it was dealt. Price: by
   Zeta price, high to low, with the unpriced last (ranked on cheapest). */
const SORTS = {
	recent: (a, b) => b.pack - a.pack || a.slot - b.slot,
	price: (a, b) =>
		(exactOf(b) ?? -1) - (exactOf(a) ?? -1) ||
		(cheapestOf(b) ?? -1) - (cheapestOf(a) ?? -1) ||
		SORTS.recent(a, b),
	name: (a, b) => a.card.name.localeCompare(b.card.name) || SORTS.recent(a, b),
};

function renderPulls() {
	const pulls = session.packs.flatMap((p) => p.pulls).sort(SORTS[sortBy]);
	el.pulls.replaceChildren(...pulls.map((p, i) => buildCard(p, i, true)));
}

function setSort(key) {
	sortBy = key;
	el.sortButtons.forEach((btn) =>
		btn.setAttribute("aria-pressed", String(btn.dataset.sort === key)),
	);
	hideTip();
	renderPulls();
}

function setStatsOpen(open) {
	el.stats.hidden = !open;
	el.statsToggle.setAttribute("aria-expanded", String(open));
	if (!open) return;

	renderStats();
	// Replay the slide-in each time it opens.
	el.stats.classList.remove("is-entering");
	void el.stats.offsetWidth;
	el.stats.classList.add("is-entering");
	el.stats.scrollIntoView({
		behavior: reducedMotion.matches ? "auto" : "smooth",
		block: "start",
	});
}

/* --- info dialog --------------------------------------------------------- */

function openInfo() {
	hideTip();
	el.info.showModal();
}

// A click on the backdrop lands on the <dialog> itself, but so does one on its
// padding -- so close only when the click is outside the dialog's box.
function infoBackdropClick(e) {
	const r = el.info.getBoundingClientRect();
	const inside =
		e.clientX >= r.left && e.clientX <= r.right &&
		e.clientY >= r.top && e.clientY <= r.bottom;
	if (e.target === el.info && !inside) el.info.close();
}

/* --- flow --------------------------------------------------------------- */

function deal(pulls) {
	hideTip();
	rerollTitleFont();
	const pack = record(pulls);
	el.row.replaceChildren(...pulls.map((p, i) => buildCard(p, i)));
	renderLedger(pack);
	el.reveal.hidden = false;
}

function open() {
	if (opening || !db) return;
	opening = true;

	const pulls = openPack();
	// Warm the images so cards don't slide in as empty frames.
	pulls.forEach((p) => {
		new Image().src = imageFor(p);
	});

	el.pack.classList.add("is-opening");
	setTimeout(() => {
		el.stage.classList.add("is-gone");
		deal(pulls);
		el.pack.classList.remove("is-opening");
		opening = false;
	}, 260);
}

function again() {
	const pulls = openPack();
	pulls.forEach((p) => {
		new Image().src = imageFor(p);
	});
	deal(pulls);
}

function reset() {
	hideTip();
	setStatsOpen(false);
	el.reveal.hidden = true;
	el.row.replaceChildren();
	el.stage.classList.remove("is-gone");
	window.scrollTo(0, 0);
}

paintTheme();
el.theme.addEventListener("click", toggleTheme);
el.infoOpen.addEventListener("click", openInfo);
el.infoClose.addEventListener("click", () => el.info.close());
el.info.addEventListener("click", infoBackdropClick);

el.pack.addEventListener("click", open);
el.again.addEventListener("click", again);
el.reset.addEventListener("click", reset);
el.statsToggle.addEventListener("click", () => setStatsOpen(el.stats.hidden));
el.sortButtons.forEach((btn) =>
	btn.addEventListener("click", () => setSort(btn.dataset.sort)),
);

load();
