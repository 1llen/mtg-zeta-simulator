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
	colophon: document.getElementById("colophon"),
	odds: document.getElementById("odds"),
	stage: document.getElementById("stage"),
	pack: document.getElementById("pack"),
	reveal: document.getElementById("reveal"),
	row: document.getElementById("row"),
	total: document.getElementById("total"),
	run: document.getElementById("run"),
	again: document.getElementById("again"),
	reset: document.getElementById("reset"),
	status: document.getElementById("status"),
};

let db = null;
let pools = {};
let opening = false;
const session = {
	packs: 0,
	value: 0,
	best: null,
	treatments: { standard: 0, negative: 0, banding: 0 },
};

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

/* Which price tier from cards.json the page shows and totals. "market" is what
   copies actually change hands for; price_usd is the cheapest single listing,
   which reads optimistically on anything with a thin market -- and every card
   here has a thin market, since nothing Zeta-specific has traded yet. Both
   tiers are in the database, so this is the only line to change to switch. */
const PRICE_FIELD = "price_usd_market";

// Null rather than 0 when a card has no price on this tier, so money() can tell
// "no listings" apart from "free" -- the arithmetic below coalesces its own.
const priceOf = (card) => card[PRICE_FIELD] ?? null;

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
			el.status.textContent =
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

	// Which of the three image sources this copy is running is worth being able
	// to check, but not worth a line of its own in the colophon.
	el.colophon.title = {
		local: "Card art: the local images/ tree",
		scryfall: `Card art: Scryfall, ${remoteSize} rendering`,
		embedded: "Card art: embedded in this page",
	}[imageSource];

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

function buildCard(pull, index) {
	const wrap = document.createElement("figure");
	wrap.className = "card is-dealing";
	// A little hand-laid tilt so the row doesn't read as a spreadsheet. Widening
	// this past 1.5deg means widening the .row gap floor in style.css to match:
	// a tilted card's bottom corners carry its rarity and price out toward its
	// neighbours, and the gap is sized to absorb exactly this much lean.
	wrap.style.setProperty(
		"--tilt",
		`${(Math.random() * 3 - 1.5).toFixed(2)}deg`,
	);
	// The stagger lives in CSS as an animation-delay, so no timers are needed
	// and nothing can leave a card behind if a callback is dropped.
	wrap.style.setProperty("--delay", `${120 + index * 105}ms`);

	const frame = document.createElement("div");
	frame.className = "card-frame";

	const img = document.createElement("img");
	img.src = imageFor(pull);
	img.alt = `${pull.card.name} — ${db.treatments[pull.treatment].label}`;
	img.loading = "eager";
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
	slot.textContent = pull.slotLabel;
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

	const line = document.createElement("span");
	line.className = "line";

	const rarity = document.createElement("span");
	rarity.className = `rarity ${pull.rarity} f-arial-b`;
	rarity.textContent = pull.rarity;

	const price = document.createElement("span");
	price.className = "price f-times-b";
	price.textContent = money(priceOf(pull.card));

	line.append(rarity, price);
	meta.append(slotRow, name, line);
	wrap.append(frame, meta);

	return wrap;
}

function renderLedger(pulls) {
	const value = pulls.reduce((sum, p) => sum + (priceOf(p.card) || 0), 0);
	el.total.textContent = money(value);

	// Only for the session line below -- this pack's own treatments are already
	// flagged on the cards themselves, so the ledger doesn't restate them.
	const best = pulls.reduce((a, b) =>
		(priceOf(b.card) || 0) > (priceOf(a.card) || 0) ? b : a,
	);

	session.packs += 1;
	session.value += value;
	for (const p of pulls) session.treatments[p.treatment] += 1;
	if (!session.best || (priceOf(best.card) || 0) > (session.best.price || 0)) {
		session.best = { name: best.card.name, price: priceOf(best.card) };
	}

	const avg = session.value / session.packs;
	const nonStandard = session.treatments.negative + session.treatments.banding;
	el.run.textContent =
		`${session.packs} pack${session.packs === 1 ? "" : "s"} this session · ` +
		`average ${money(avg)} · ` +
		`${nonStandard} of ${session.packs * db.pack.size} cards non-standard · ` +
		`best ${session.best.name} ${money(session.best.price)}`;
}

/* --- flow --------------------------------------------------------------- */

function deal(pulls) {
	rerollTitleFont();
	el.row.replaceChildren(...pulls.map(buildCard));
	renderLedger(pulls);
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
	el.reveal.hidden = true;
	el.row.replaceChildren();
	el.stage.classList.remove("is-gone");
}

paintTheme();
el.theme.addEventListener("click", toggleTheme);

el.pack.addEventListener("click", open);
el.again.addEventListener("click", again);
el.reset.addEventListener("click", reset);

load();
