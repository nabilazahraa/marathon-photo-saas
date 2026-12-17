import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { DEFAULT_BRAND } from "../src/lib/brand-color.ts";
import { brandingRows, colourCheck, knownTimezone, PRESETS, runnersSee, swatchLabel, swatches } from "../src/lib/event-details.ts";

// P6-021: "Details and branding" from the approved round 17 boards (StaffEventDetails-ia2j,
// StaffEventBranding-5zs6, StaffEventDetailsStates-eg2d). A visual rebuild with the same reads,
// role gate, server actions and form fields; the default brand colour is the fotosho indigo.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/details";
const details = read(`${DIR}/page.tsx`);
const when = read(`${DIR}/WhenFields.tsx`);
const branding = read(`${DIR}/branding/page.tsx`);
const workspace = read(`${DIR}/branding/BrandingWorkspace.tsx`);
const preview = read(`${DIR}/EventPreview.tsx`);
const framer = read("src/components/BrandingFramer.tsx");
const css = read(`${DIR}/details.css`);
const squash = (s: string) => s.replace(/\s+/g, " ");

describe("details helpers (P6-021)", () => {
  it("reads the start back as the event page shows it", () => {
    assert.deepEqual(runnersSee("2026-12-13T06:00", "Asia/Karachi"), { text: "13 Dec 2026, 06:00 (Asia/Karachi)", warn: false });
    assert.deepEqual(runnersSee(" 2027-01-02T18:30 ", " Europe/London "), { text: "2 Jan 2027, 18:30 (Europe/London)", warn: false });
    assert.deepEqual(runnersSee("", "Asia/Karachi"), { text: "Not scheduled. Add a start date before publishing.", warn: true });
    assert.deepEqual(runnersSee("2026-12-13T06:00", "Asia/Karac"), { text: "Check the timezone: use an IANA name, for example Asia/Karachi.", warn: true });
    assert.equal(knownTimezone(""), false);
    assert.equal(knownTimezone("UTC"), true);
    // Intl accepts other spellings that the API refuses: only the exact name passes (review round 1).
    for (const loose of ["asia/karachi", "ASIA/KARACHI", "utc"]) {
      assert.equal(knownTimezone(loose), false, loose);
      assert.equal(runnersSee("2026-12-13T06:00", loose).warn, true, loose);
    }
    // ICU turns some current names into older ones; the API takes them, so they pass (review round 2).
    for (const zone of ["Asia/Kolkata", "Europe/Kyiv", "Etc/UTC", "Asia/Kathmandu", "America/Argentina/Buenos_Aires", "Etc/GMT+5", "GMT"]) {
      assert.equal(knownTimezone(zone), true, zone);
      assert.equal(runnersSee("2026-12-13T06:00", zone).warn, false, zone);
    }
    for (const wrong of ["asia/kolkata", "Asia/kolkata", "Not/AZone"]) assert.equal(knownTimezone(wrong), false, wrong);
  });

  it("lists where branding stands, with the indigo when no colour is saved", () => {
    assert.deepEqual(brandingRows({ hasCover: true, hasLogo: false, brandPrimaryColor: "#1d4ed8" }), [
      { key: "cover", label: "Cover image", set: true },
      { key: "logo", label: "Logo", set: false },
      { key: "colour", label: "Brand colour #1D4ED8", set: true },
    ]);
    assert.deepEqual(brandingRows({ hasCover: false, hasLogo: false, brandPrimaryColor: null })[2], {
      key: "colour",
      label: "Brand colour: the fotosho indigo until you pick one",
      set: false,
    });
  });

  it("offers two logo colours then presets, the indigo first among them", () => {
    assert.equal(DEFAULT_BRAND, "#151447");
    assert.equal(PRESETS[0], "#151447");
    assert.ok(!PRESETS.includes("#214E3D" as never));
    assert.deepEqual(swatches([], null), ["#151447", "#C8102E", "#1D4ED8", "#F5C400", "#111827"]);
    assert.deepEqual(swatches(["#1d4ed8", "#f5c400", "#00ff00"], null), ["#1D4ED8", "#F5C400", "#151447", "#C8102E", "#111827"]);
    assert.deepEqual(swatches([], "#7a7a7a").at(-1), "#7A7A7A");
    assert.equal(swatches([], "#151447").length, 5);
    assert.equal(swatchLabel(2), "The first two are suggested from your logo, then presets");
    assert.equal(swatchLabel(1), "The first is suggested from your logo, then presets");
    assert.equal(swatchLabel(0), "Presets, or enter any hex colour");
  });

  it("checks readability with the ratio, never rounding a failure up to 4.5:1", () => {
    assert.deepEqual(colourCheck(null), { ratio: "17.2:1", readable: true, textColour: "white", note: " (the fotosho indigo, used when no colour is set).", isDefault: true });
    assert.deepEqual(colourCheck("#1D4ED8"), { ratio: "6.7:1", readable: true, textColour: "white", note: ".", isDefault: false });
    assert.equal(colourCheck("#F5C400").textColour, "near-black");
    const low = colourCheck("#7A7A7A");
    assert.equal(low.readable, false);
    assert.equal(low.ratio, "4.3:1");
    assert.equal(low.note, ", below the 4.5:1 needed for readable text. Pick a darker or lighter colour.");
    // #767676 on white is 4.54:1 and passes; a grey a shade lighter fails at 4.4x and is cut to 4.4.
    assert.equal(colourCheck("#787878").readable, false);
    assert.match(colourCheck("#787878").ratio, /^4\.[0-4]:1$/);
  });
});

describe("details page (P6-021 keeps P6-008)", () => {
  it("keeps the role gate, the action and every field name", () => {
    assert.match(details, /await requireEvent\(orgId, eventId, "manage"\)/);
    assert.match(details, /action=\{updateEvent\}/);
    for (const field of ['name="organizationId"', 'name="eventId"', 'name="name"', 'name="slug"', 'name="locationLabel"']) assert.ok(details.includes(field), field);
    for (const field of ['name="startsAt" type="datetime-local"', 'name="timezoneName"']) assert.ok(when.includes(field), field);
    assert.match(details, /pattern="\[a-z0-9\]\+\(-\[a-z0-9\]\+\)\*"/);
    assert.match(details, /startsAt=\{toLocalInput\(event\.startsAt, event\.timezoneName\)\}/);
    // No API reads beyond requireEvent.
    assert.doesNotMatch(details, /client\.get/);
  });

  it("draws the round 17 sections, read-back and aside", () => {
    const flat = squash(details);
    for (const text of [
      "<h2 id=\"det-name\">Name</h2> <p>On the event page, the event card and runners’ emails</p>",
      "<h2 id=\"det-when\">When</h2> <p>Required before publishing</p>",
      "<h2 id=\"det-where\">Where</h2> <p>Optional</p>",
      "Shown under the name on the event page.</span>",
      "Save details</button> <p>Runners see changes as soon as you save.</p>",
      "How runners see it",
      "The event card in the homepage’s event list: the saved name and start date, with the cover, else the logo, else the initials.",
      "Open branding",
      "Open gallery mode",
      "Free, prepaid or paid is set on the gallery mode page by owners, admins and billing members.",
    ]) assert.ok(flat.includes(text), text);
    assert.match(when, /<span>Runners see<\/span>/);
    assert.match(when, /role="status"/);
    assert.match(details, /className="hm-btn hm-btn--primary hm-det-btn">Save details/);
    // One lime button on the page.
    assert.equal((details.match(/hm-btn--primary/g) ?? []).length, 1);
  });

  it("says a taken web address name under the field instead of a second flash", () => {
    assert.match(details, /const slugTaken = search\.error === "conflict";/);
    assert.match(details, /<Flash params=\{slugTaken \? \{ \.\.\.search, error: undefined \} : search\} \/>/);
    assert.match(details, /aria-invalid=\{slugTaken \? "true" : undefined\}/);
    assert.match(details, /\{ERRORS\.conflict\}/);
  });
});

describe("branding page (P6-021)", () => {
  it("keeps the role gate, the three actions and the fresh image addresses", () => {
    assert.match(branding, /await requireEvent\(orgId, eventId, "manage"\)/);
    assert.match(branding, /upload=\{uploadBranding\}/);
    assert.match(branding, /remove=\{removeBranding\}/);
    assert.match(branding, /saveColor=\{saveBrandColor\}/);
    assert.match(workspace, /<form action=\{props\.saveColor\}/);
    assert.match(workspace, /name="brandPrimaryColor"/);
    assert.match(workspace, /pattern="#\[0-9A-Fa-f\]\{6\}"/);
    assert.match(workspace, /name="kind" value=\{kind\}/);
  });

  it("names the fotosho indigo, not the old green", () => {
    assert.match(workspace, />Use fotosho indigo</);
    assert.match(workspace, /placeholder=\{DEFAULT_BRAND\}/);
    for (const source of [workspace, preview, framer, css]) {
      assert.doesNotMatch(source, /default green|site green|214E3D/i);
    }
  });

  it("draws the steps, the check and the preview, one lime button", () => {
    for (const title of ['title="Cover image"', 'title="Logo"', 'title="Brand colour"']) assert.ok(workspace.includes(title), title);
    assert.match(workspace, /\{done \? <Tick \/> : n\}/);
    assert.match(squash(workspace), /Text on this colour will be <strong>\{check\.textColour\}<\/strong>/);
    assert.match(workspace, /\["page", "Event page"\],\s*\["card", "Event card"\],\s*\["phone", "Phone"\]/);
    assert.match(workspace, /On its white tile/);
    assert.match(workspace, /On the cover, as runners see it/);
    assert.equal((workspace.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(framer, /The dashed lines show what a phone keeps\./);
    assert.match(framer, /hm-det-phone/);
  });

  it("tells the truth about what runners see (review round 1)", () => {
    // Runner pages do not use the brand colour: the drawings of them never do.
    assert.doesNotMatch(preview, /color=|brandVars\((?!color)/);
    assert.doesNotMatch(squash(details + workspace), /<(Cover|Tile|EventCardPreview|EventPagePreview)[^>]*color=/);
    const at = css.indexOf("\n.hm-det-tile {");
    const tile = css.slice(at, css.indexOf("}", at));
    assert.match(tile, /color: var\(--color-ink\)/);
    assert.match(css, /\.hm-det-cover--none \{ background: var\(--color-ink\);/);
    assert.doesNotMatch(css, /cover--brand/);
    // The signed-out event page shows no logo beside the name (EventHero); only the strip does.
    const page = preview.slice(preview.indexOf("export function EventPagePreview"));
    assert.doesNotMatch(page, /<Tile/);
    // The homepage card: cover, else logo, else initials; the name and the day only.
    assert.match(preview, /event\.coverSrc \? \(/);
    assert.match(preview, /\) : event\.logoSrc \? \(/);
    assert.match(preview, /\{formatDate\(event\.startsAt, event\.timezoneName\)\}/);
    assert.doesNotMatch(preview, /formatDateTime|locationLabel|organizerName|By \{/);
    // The colour is saved but not shown to runners; cover and logo show at once.
    assert.match(workspace, /Saved for this event\. Runner pages don’t show the brand colour yet\./);
    assert.match(squash(workspace), /Cover and logo changes show on the public page as soon as you save\./);
    assert.doesNotMatch(workspace, /Changes show on the public page as soon as you save|the colour you pick/);
    assert.match(framer, /No cover yet: runners see a plain dark header, and your logo or the event’s initials in the event list\./);
    assert.doesNotMatch(framer, /runners see the brand colour/);
  });

  it("never puts the brand colour on the runner's Email me a code button (owner, 17 Dec 2026)", () => {
    assert.match(preview, /<span className="hm-det-pv__button" aria-hidden="true">Email me a code<\/span>/);
    const rule = css.slice(css.indexOf(".hm-det-pv__button {"), css.indexOf("}", css.indexOf(".hm-det-pv__button {")));
    assert.match(rule, /background: var\(--color-accent\)/);
    assert.doesNotMatch(rule, /hm-det-brand/);
    assert.doesNotMatch(workspace, /Email me a code/);
  });
});

describe("details.css (P6-021)", () => {
  it("uses only hm- selectors, tokens, no transitions or animation, no tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)]
      .flatMap((m) => m[1]!.split(/,(?![^(]*\))/).map((x) => x.trim()))
      .filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 50);
    for (const selector of selectors) assert.match(selector, /^\.hm\b|^\.hm-/, selector);
    assert.doesNotMatch(plain, /transition:(?!\s*none)|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing:(?!\s*0[;\s}])/);
    assert.doesNotMatch(plain, /small-caps/);
    // Colours come from tokens or the brand variables only.
    assert.doesNotMatch(plain, /#[0-9a-fA-F]{3,8}\b|rgb\(/);
  });

  it("gives phones 44px controls", () => {
    const phone = css.slice(css.indexOf("@media (max-width: 60rem)"));
    assert.match(phone, /\.hm \.hm-det-plain, \.hm \.hm-det-remove, \.hm \.hm-det-btn, \.hm \.hm-det-seg button, \.hm-det \.tabs a \{ min-height: 44px; \}/);
  });
});
