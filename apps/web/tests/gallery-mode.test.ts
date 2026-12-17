import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  FEE_OPEN,
  KEY_RULES,
  MODES,
  MODE_LABEL,
  MODE_WHAT,
  countText,
  modeFact,
  modeNow,
  modeWarnings,
  parseGalleryMode,
  priceText,
  pricesOf,
  runnersSee,
  sellingText,
  switchLines,
  type GalleryMode,
  type ModeFacts,
} from "../src/lib/gallery-mode.ts";
import { ERRORS, errorCodeFor } from "../src/lib/notices.ts";
import { stopEnterOnRadio } from "../src/app/dashboard/o/[orgId]/events/[eventId]/gallery-mode/ModeFieldset.tsx";
import type { Price } from "../src/lib/types.ts";

// P6-029: the event Gallery mode page from the approved round 25 boards (StaffEventGallery-5c7v,
// StaffEventGallerySwitch-q4qo, StaffEventGalleryStates-5vtv). Every consequence line was checked
// against the API (see lib/gallery-mode.ts); these tests hold the wording to it.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/gallery-mode";
const page = read(`${DIR}/page.tsx`);
const css = read(`${DIR}/gallery-mode.css`);
const actions = read(`${DIR}/actions.ts`);
const fieldset = read(`${DIR}/ModeFieldset.tsx`);
const squash = (s: string) => s.replace(/\s+/g, " ");

// The real server action, with only the staff session module stood in: act() runs the change and
// keeps its result or error, staffClient() records what would be sent to the API.
type Sent = [string, string, unknown];
const record: { result?: unknown; error?: unknown; sent: Sent[] } = { sent: [] };
(globalThis as { __gm?: typeof record }).__gm = record;
const STAFF_STUB = `export async function act(path, run) { try { globalThis.__gm.result = await run(); } catch (error) { globalThis.__gm.error = error; } }
export async function staffClient() { return { send: async (method, path, options) => { globalThis.__gm.sent.push([method, path, options]); } }; }`;
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.endsWith("/server/staff.ts") && context.parentURL?.includes("gallery-mode/actions.ts")) {
      return { url: `data:text/javascript,${encodeURIComponent(STAFF_STUB)}`, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});
const { updateGalleryMode } = await import(`../${DIR}/actions.ts`);
hooks.deregister();
const ORG = "11111111-1111-4111-8111-111111111111";
const EVENT = "aaaaaaaa-0000-4000-8000-000000000001";
async function submit(fields: Record<string, string>) {
  record.result = undefined;
  record.error = undefined;
  record.sent = [];
  const form = new FormData();
  form.set("organizationId", ORG);
  form.set("eventId", EVENT);
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  await updateGalleryMode(form);
  return record;
}

const price = (productKind: string, priceMinor: string, currency = "PKR"): Price => ({
  id: `00000000-0000-4000-8000-00000000000${productKind === "single_photo" ? 1 : 2}`,
  productKind,
  currency,
  priceMinor,
  createdAt: "2026-12-01T00:00:00Z",
});
const both = pricesOf([price("single_photo", "50000"), price("all_event_photos", "250000")]);
const singleOnly = pricesOf([price("single_photo", "50000")]);
const bundleOnly = pricesOf([price("all_event_photos", "250000")]);
const none = pricesOf([]);
const on = { enabled: true, currency: "PKR" };
const off = { enabled: false, currency: null };
const facts = (over: Partial<ModeFacts> = {}): ModeFacts => ({ mode: "paid", published: true, prices: both, selling: on, ...over });

describe("modes", () => {
  it("parses only the three modes, in the board's order", () => {
    assert.deepEqual(MODES, ["paid", "free", "prepaid"]);
    for (const mode of MODES) assert.equal(parseGalleryMode(mode), mode);
    for (const value of [undefined, null, "", "PAID", "voucher", 1]) assert.equal(parseGalleryMode(value), null);
    assert.deepEqual(MODE_LABEL, { paid: "Paid", free: "Free", prepaid: "Prepaid" });
  });

  it("says what each mode means, as the app always has", () => {
    assert.equal(MODE_WHAT.paid, "Runners buy single photos or all their photos at your prices.");
    assert.equal(MODE_WHAT.free, "Every registered runner gets all their photos at no charge, including any added later.");
    assert.equal(MODE_WHAT.prepaid, "Photos are included in the race entry. Runners get access through vouchers; nothing is sold here.");
  });

  it("states the 20% for Paid only, and leaves the Free and Prepaid fee open (no 'no fee')", () => {
    assert.deepEqual(modeFact("paid"), { text: "Fotosho takes 20% of each sale.", bad: false });
    assert.deepEqual(modeFact("free"), { text: `Nothing is sold. ${FEE_OPEN}`, bad: false });
    assert.equal(FEE_OPEN, "How Free and Prepaid galleries are charged is still to be decided.");
    assert.equal(modeFact("prepaid").bad, true);
    assert.match(modeFact("prepaid").text, /^Race vouchers aren’t available yet, so in this mode no runner can buy photos or get them free\.$/);
    for (const mode of MODES) assert.doesNotMatch(modeFact(mode).text, /no fee/i);
  });
});

describe("the strip", () => {
  it("prices in words, from the event's real prices", () => {
    assert.equal(priceText(both), "PKR 500 a photo, or PKR 2,500 for all of them");
    assert.equal(priceText(singleOnly), "PKR 500 a photo");
    assert.equal(priceText(bundleOnly), "PKR 2,500 for all of them");
    assert.equal(priceText(pricesOf([price("single_photo", "12345", "USD")])), "USD 123.45 a photo");
  });

  it("the mode now, with what follows from it", () => {
    assert.deepEqual(modeNow(facts()), { name: "Paid", what: "Runners buy their photos", then: "At your prices: PKR 500 a photo, or PKR 2,500 for all of them." });
    assert.equal(modeNow(facts({ prices: none })).then, "No prices yet, so nothing can be bought.");
    assert.equal(modeNow(facts({ prices: null })).then, "Your prices couldn’t be loaded. Reload to try again.");
    assert.deepEqual(modeNow(facts({ mode: "free" })), { name: "Free", what: "Runners get their photos free", then: "Each one taps Get my photos once and gets all of them." });
    assert.deepEqual(modeNow(facts({ mode: "prepaid" })), {
      name: "Prepaid",
      what: "Photos come with the race entry",
      then: "Race vouchers aren’t available yet, so no runner can buy photos or get them free.",
    });
  });

  it("selling on, off or not loaded", () => {
    assert.deepEqual(sellingText(on), { strong: "Selling is on", rest: " in PKR." });
    assert.deepEqual(sellingText({ enabled: true, currency: null }), { strong: "Selling is on", rest: "." });
    assert.deepEqual(sellingText(off), { strong: "Selling is off.", rest: "" });
    assert.deepEqual(sellingText(null), { strong: "Selling", rest: " couldn’t be loaded." });
  });

  it("counts with thousands commas, never negative", () => {
    assert.equal(countText(1284), "1,284");
    assert.equal(countText(0), "0");
    assert.equal(countText(-3), "0");
  });

  it("notes: unpublished events, Paid without prices, Paid with selling off", () => {
    assert.deepEqual(modeWarnings(facts()), []);
    assert.deepEqual(modeWarnings(facts({ published: false })).map((n) => n.text), [
      "This event isn’t published, so runners can’t get or download photos, whichever mode you choose.",
    ]);
    assert.deepEqual(modeWarnings(facts({ prices: none })), [{ key: "no-prices", text: "Nothing is for sale yet: runners see previews only." }]);
    assert.deepEqual(modeWarnings(facts({ selling: off })), [{ key: "selling-off", text: "Runners can’t buy until selling is on." }]);
    // No prices is the first thing to fix; nothing is said when a part couldn't be loaded.
    assert.deepEqual(modeWarnings(facts({ prices: none, selling: off })).map((n) => n.key), ["no-prices"]);
    assert.deepEqual(modeWarnings(facts({ prices: null, selling: null })), []);
    for (const mode of ["free", "prepaid"] as const) assert.deepEqual(modeWarnings(facts({ mode, prices: none, selling: off })), []);
  });
});

describe("what runners see (the gallery's own words, GalleryShopView.tsx)", () => {
  it("Paid: the real prices as the gallery prints them, and its button", () => {
    assert.deepEqual(runnersSee("paid", facts()), { line: "PKR 500.00 each · or all your photos for PKR 2500.00", button: "Buy all my photos" });
    assert.deepEqual(runnersSee("paid", facts({ prices: singleOnly })), { line: "PKR 500.00 each", button: "Buy now" });
    assert.deepEqual(runnersSee("paid", facts({ prices: bundleOnly })), {
      line: "All your photos for PKR 2500.00, including any added later",
      button: "Buy all my photos",
    });
  });

  it("Paid with nothing for sale shows previews only, and nothing is guessed when prices can't be read", () => {
    assert.deepEqual(runnersSee("paid", facts({ prices: none })), { line: "Previews only: nothing is for sale until you set prices.", button: null });
    assert.deepEqual(runnersSee("paid", facts({ selling: off })), { line: "Previews only: nothing is for sale until selling is on.", button: null });
    assert.equal(runnersSee("paid", facts({ prices: null })).button, null);
    assert.equal(runnersSee("paid", facts({ selling: null })).button, null);
  });

  it("Free and Prepaid", () => {
    assert.deepEqual(runnersSee("free", facts()), { line: "The organizer has made this event’s photos free for every runner.", button: "Get my photos" });
    assert.deepEqual(runnersSee("prepaid", facts()), { line: "Photos for this event are prepaid. Access comes with your race voucher.", button: null });
    const shop = read("src/app/events/[eventId]/me/GalleryShopView.tsx");
    assert.match(shop, /The organizer has made this event&apos;s photos free for every runner\./);
    assert.match(shop, /<button type="submit">Get my photos<\/button>/);
    assert.match(shop, /Photos for this event are prepaid\. Access comes with your race voucher\./);
    assert.match(shop, /Buy all my photos/);
    assert.match(shop, /" · or "/);
  });
});

describe("switching: what changes for runners", () => {
  const pairs: [GalleryMode, GalleryMode][] = MODES.flatMap((from) => MODES.filter((to) => to !== from).map((to) => [from, to] as [GalleryMode, GalleryMode]));
  const NOT_STARTED = "An order whose payment hasn’t started can’t go on to payment: the runner is told “The organizer changed how this gallery is sold. Reload the page.”";
  const STARTED = "A runner already on the payment page can still finish paying, and gets those photos once the payment is confirmed. Refund them on Sales and refunds if you need to.";

  it("nothing for the same mode", () => {
    for (const mode of MODES) assert.deepEqual(switchLines(mode, mode, facts()), []);
  });

  it("Paid to Free", () => {
    assert.deepEqual(switchLines("paid", "free", facts()), [
      "Runners who bought photos keep them. Switching doesn’t refund anyone; refunds are on Sales and refunds.",
      "Every registered runner can tap Get my photos and get all their photos, including any added later.",
      NOT_STARTED,
      STARTED,
      `Coupons stop working. Nothing is sold. ${FEE_OPEN}`,
      "If you switch back to Paid later, runners who got photos free keep them.",
    ]);
  });

  it("Paid to Prepaid: vouchers aren't available, so no runner can buy or get photos", () => {
    assert.deepEqual(switchLines("paid", "prepaid", facts()), [
      "Runners who bought photos keep them. Switching doesn’t refund anyone; refunds are on Sales and refunds.",
      "Runners see “Photos for this event are prepaid. Access comes with your race voucher.” Race vouchers aren’t available yet, so no runner can buy photos or get them free.",
      NOT_STARTED,
      STARTED,
      "Coupons stop working.",
    ]);
  });

  it("Free to Paid, with prices and selling on, selling off, no prices, or not loaded", () => {
    const keep = "Runners who already have photos keep them, whether they bought them or got them free. Switching doesn’t refund anyone.";
    const fee = "Fotosho takes 20% of each sale. Your coupons work while the gallery is Paid.";
    assert.deepEqual(switchLines("free", "paid", facts({ mode: "free" })), [keep, "Everyone else buys at your prices: PKR 500 a photo, or PKR 2,500 for all of them.", fee]);
    assert.deepEqual(switchLines("free", "paid", facts({ mode: "free", selling: off })), [
      keep,
      "Selling is off, so runners see previews only until you turn it on in Sales and refunds.",
      fee,
    ]);
    assert.deepEqual(switchLines("free", "paid", facts({ mode: "free", prices: none })), [
      keep,
      "No prices are set, so runners see previews only until you set them on Prices and fees.",
      fee,
    ]);
    assert.equal(switchLines("free", "paid", facts({ mode: "free", prices: null }))[1], "Everyone else buys at the prices on Prices and fees, while selling is on.");
    assert.equal(switchLines("prepaid", "paid", facts({ mode: "prepaid" }))[1], "Runners buy at your prices: PKR 500 a photo, or PKR 2,500 for all of them.");
  });

  it("Free to Prepaid, Prepaid to Free", () => {
    const lines = switchLines("free", "prepaid", facts({ mode: "free" }));
    assert.ok(lines.includes("Runners who haven’t tapped Get my photos yet can’t get them any more."));
    assert.deepEqual(switchLines("prepaid", "free", facts({ mode: "prepaid" })).slice(1), [
      "Every registered runner can tap Get my photos and get all their photos, including any added later.",
      `Nothing is sold. ${FEE_OPEN}`,
    ]);
  });

  it("unpaid orders are refused only when leaving Paid; a started payment can always finish; no invented numbers or 'no fee'", () => {
    for (const [from, to] of pairs) {
      const lines = switchLines(from, to, facts({ mode: from }));
      assert.equal(lines.includes(NOT_STARTED), from === "paid", `${from} to ${to}`);
      assert.equal(lines.includes(STARTED), from === "paid", `${from} to ${to}`);
      assert.match(lines[0] ?? "", /keep them/);
      for (const line of lines) {
        assert.doesNotMatch(line, /no fee/i, line);
        assert.doesNotMatch(line, /1,284|2,340/, line);
      }
    }
  });

  it("before you switch: the rules that hold in every mode", () => {
    assert.deepEqual(KEY_RULES.map((rule) => rule.term), [
      "What runners have stays theirs",
      "Orders not yet paying are checked again",
      "Prices and selling stay",
      "Coupons",
      "Who can change it",
    ]);
    assert.equal(KEY_RULES[4]?.text, "Owners, admins and billing staff on this event.");
  });
});

describe("gallery-mode page", () => {
  it("keeps the billing gate and reads only what this role may read", () => {
    assert.match(page, /requireEvent\(orgId, eventId, "billing"\)/);
    assert.match(page, /load\(client\.get<\{ eventId: string; mode: GalleryMode \}>\(`\$\{api\}\/gallery-mode`\)\)/);
    for (const path of ["pricing", "payments", "sales/summary"]) assert.ok(page.includes(`optional(client.get<`) && page.includes(`\${api}/${path}\`)`), path);
  });

  it("has no save button until another mode is picked: one Switch to per other mode, sending the mode it names", () => {
    assert.doesNotMatch(page, /Save gallery mode/);
    assert.match(page, /<input type="radio" name="pick" value=\{mode\} defaultChecked=\{isNow\}/);
    assert.match(squash(page), /\{MODES\.filter\(\(mode\) => mode !== current\)\.map\(\(to\) => \(/);
    assert.match(page, /<button type="submit" name="mode" value=\{to\} className="hm-btn hm-btn--primary">Switch to \{MODE_LABEL\[to\]\}<\/button>/);
    assert.match(page, /<button type="reset" className="hm-gm-plain">Keep \{MODE_LABEL\[current\]\}<\/button>/);
    assert.match(page, /Switching from \{MODE_LABEL\[current\]\} to \{MODE_LABEL\[to\]\}/);
    assert.equal(page.match(/hm-btn--primary/g)?.length, 1);
    assert.match(page, /Pick another mode to see what changes for runners before you switch\./);
  });

  it("draws what runners see, never as a real button", () => {
    assert.match(squash(page), /<span className="hm-gm-sees__btn"> <span className="visually-hidden">A button: <\/span> \{sees\.button\} <\/span>/);
    assert.match(css, /\.hm-gm-sees__btn \{[^}]*border: var\(--rule-hair\) dashed/);
  });

  it("shows the panel of the picked mode with CSS, every panel without :has", () => {
    assert.match(css, /@supports selector\(:has\(a\)\) \{/);
    for (const mode of MODES) assert.match(css, new RegExp(`\\.hm-gm-form:has\\(\\.hm-gm-opt--${mode} input:checked\\) \\.hm-gm-chg--${mode} \\{ display: flex; \\}`));
    assert.match(css, /\.hm-gm-form:has\(\.hm-gm-opt:not\(\.is-now\) input:checked\) \.hm-gm-key \{ display: none; \}/);
  });

  it("the action and its validation are unchanged", () => {
    assert.match(actions, /const MODES = new Set\(\["free", "prepaid", "paid"\]\);/);
    assert.match(actions, /const mode = form\.get\("mode"\);/);
    assert.match(actions, /if \(typeof mode !== "string" \|\| !MODES\.has\(mode\)\) throw new FormError\("mode is invalid"\);/);
    assert.match(actions, /send\("PUT", `\/v1\/organizer\/events\/\$\{eventId\}\/gallery-mode`, \{ body: \{ mode \} \}\)/);
  });
});

describe("switching needs the picked mode and its own button (review round 1)", () => {
  it("puts a disabled default button first in the form, then one that sends no mode, before any Switch button", () => {
    assert.match(
      squash(page),
      /<form className="hm-gm-form" action=\{updateGalleryMode\}> \{\/\*[^*]*\*\/\} <button type="submit" disabled hidden aria-hidden="true" tabIndex=\{-1\} \/> <button type="submit" hidden aria-hidden="true" tabIndex=\{-1\} \/> <input type="hidden" name="organizationId"/,
    );
    const form = page.slice(page.indexOf('<form className="hm-gm-form"'));
    const firstSubmit = form.indexOf('type="submit"');
    assert.equal(firstSubmit, form.indexOf('<button type="submit" disabled hidden') + '<button '.length);
    assert.ok(form.indexOf('<button type="submit" hidden aria-hidden="true" tabIndex={-1} />') < form.indexOf('name="mode" value={to}'));
  });

  it("stops Enter on a radio row in the browser (ModeFieldset), and only there", () => {
    assert.match(page, /<ModeFieldset className="hm-gm-opts">/);
    assert.match(fieldset, /^"use client";/);
    const press = (key: string, target: unknown) => {
      let stopped = false;
      stopEnterOnRadio({ key, target, preventDefault: () => (stopped = true) });
      return stopped;
    };
    assert.equal(press("Enter", { tagName: "INPUT", type: "radio" }), true);
    assert.equal(press("ArrowDown", { tagName: "INPUT", type: "radio" }), false);
    assert.equal(press(" ", { tagName: "INPUT", type: "radio" }), false);
    assert.equal(press("Enter", { tagName: "BUTTON", type: "submit" }), false);
    assert.equal(press("Enter", null), false);
  });

  it("saves when the button pressed matches the picked row", async () => {
    const out = await submit({ pick: "free", mode: "free" });
    assert.equal(out.error, undefined);
    assert.equal(out.result, "saved");
    assert.deepEqual(out.sent, [["PUT", `/v1/organizer/events/${EVENT}/gallery-mode`, { body: { mode: "free" } }]]);
  });

  it("refuses a switch whose button doesn't match the picked row, or with no row picked, and sends nothing", async () => {
    // The last two are what Enter in a radio row sends without script: the hidden button has no mode.
    const cases: Record<string, string>[] = [{ pick: "paid", mode: "free" }, { pick: "prepaid", mode: "free" }, { mode: "prepaid" }, { pick: "free" }, { pick: "paid" }];
    for (const fields of cases) {
      const out = await submit(fields);
      assert.equal(errorCodeFor(out.error), "gallery_mode_pick", JSON.stringify(fields));
      assert.deepEqual(out.sent, [], JSON.stringify(fields));
    }
    assert.equal(ERRORS.gallery_mode_pick, "Choose the mode first, then press its Switch button.");
  });

  it("keeps refusing a mode that isn't one of the three, as before", async () => {
    const out = await submit({ pick: "voucher", mode: "voucher" });
    assert.equal(errorCodeFor(out.error), "invalid");
    assert.deepEqual(out.sent, []);
  });
});

describe("gallery-mode.css", () => {
  it("keeps to the hm- system: prefixed selectors, tokens, no animation or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 20);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing: (?!0;)/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b/i, "colours come from tokens");
    assert.match(plain, /min-height: 44px/);
  });
});
