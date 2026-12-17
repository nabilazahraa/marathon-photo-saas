import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { packageBeatsSelection, packageWorthOffering } from "../src/lib/gallery-shop.ts";
import {
  FEE_PERCENT,
  feeCell,
  feeKey,
  feeSection,
  money,
  packageLine,
  packageThreshold,
  priceAmount,
  priceCell,
  runnerLines,
  salesLedger,
  sellingLine,
} from "../src/lib/pricing.ts";

// P6-028: Prices and fees, from the approved round 24 boards, with the owner's 20% fee decision
// of 17 December 2026 shown as words only (the API still runs the old fee contracts).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/pricing/page.tsx`);
const form = read(`${DIR}/pricing/PricingForm.tsx`);
const css = read(`${DIR}/pricing/pricing.css`);
const helpers = read("src/lib/pricing.ts");
const squash = (s: string) => s.replace(/\s+/g, " ");
const pkr = (units: number) => ({ minor: BigInt(units * 100), currency: "PKR" });

/** Every selector of every rule, media blocks included, comments removed. */
function selectors(source: string): string[] {
  const plain = source.replace(/\/\*[\s\S]*?\*\//g, "");
  const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
  return [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
}

describe("prices and fees: who sees it and what it reads (P6-028)", () => {
  it("keeps the billing gate: owners, admins and assigned billing members", () => {
    assert.match(page, /await requireEvent\(orgId, eventId, "billing"\)/);
  });

  it("reads prices, selling and the sales summary; no longer the fee contract or usage", () => {
    assert.match(page, /load\(client\.get<Page<Price>>\(`\$\{api\}\/pricing`\)\)/);
    assert.match(page, /client\.get<EventPayments>\(`\$\{api\}\/payments`\)\.catch\(\(\) => null\)/);
    assert.match(page, /optional\(client\.get<SalesSummary>\(`\$\{api\}\/sales\/summary`\)\)/);
    assert.equal((page.match(/client\.get</g) ?? []).length, 3);
    for (const gone of [/\/usage`/, /feeContract/, /Usage\b/, /plan-terms/, /Included photos/, /Photos over the plan/, /Estimated extra charge/]) {
      assert.doesNotMatch(page, gone);
    }
    // The sales figures are optional, but an expired session still goes to sign-in.
    assert.match(page, /unstable_rethrow\(error\);/);
    assert.match(page, /if \(error instanceof ApiError && error\.status === 401\) redirect\("\/auth\/expired"\);/);
  });

  it("links only to pages this role has in its sidebar", () => {
    assert.match(page, /const pages = new Set\(eventNavGroups\(org\.role, base\)\.flatMap\(\(group\) => group\.items\.map\(\(item\) => item\.href\)\)\);/);
    assert.match(page, /const sellHref = href\(sell\.link\);/);
    assert.match(page, /const salesHref = href\("sales"\);/);
  });

  it("keeps the save action and its fields; Save prices is the only lime button", () => {
    assert.match(page, /action=\{updatePricing\}/);
    assert.equal((form + page).match(/hm-btn--primary/g)?.length, 1);
    assert.match(form, /<button type="submit" className="hm-btn hm-btn--primary">Save prices<\/button>/);
    assert.match(form, /Untick a product to stop selling it\./);
  });

  it("works out no fee, take-home or 'yours' amount and ships no New tag or board sample", () => {
    const text = page + form + helpers;
    for (const banned of [/You get /, /Yours/, /is yours/, /what you keep/, /80%/, /100 - FEE_PERCENT/, /after 20%/, /Fotosho’s fee, 20%/, /bank transfer/, /added to your balance/, /\bNew\b/, /City Half Marathon/, /Rivertown/, /948,?000/, /PKR 80\b/]) {
      assert.doesNotMatch(text, banned, String(banned));
    }
    assert.doesNotMatch(helpers, /FEE_PERCENT\s*\/\s*100|\*\s*FEE_PERCENT|\*\s*20n?\b/);
    assert.equal(FEE_PERCENT, 20);
  });

  it("states the fee rule in words, and leaves Free and Prepaid charging open", () => {
    const flat = squash(page);
    assert.match(flat, /What runners pay for their photos, and fotosho’s fee\. Fotosho takes \{FEE_PERCENT\}% of each sale\./);
    assert.match(flat, /<h2 id="fee-title">Fotosho’s fee<\/h2>/);
    // The section's note, rate and the key come from the mode-aware helpers.
    assert.match(flat, /const fee = feeSection\(mode\);/);
    assert.match(flat, /\{fee\.note \? <p className="hm-pr-note">\{fee\.note\}<\/p> : null\}/);
    assert.match(flat, /\{fee\.rate \? \(/);
    assert.match(flat, /<p className="hm-pr-note">\{fee\.open\}<\/p>/);
    assert.match(flat, /\{feeKey\(mode\)\.map\(/);
    assert.match(flat, /This event’s sales didn’t load\. Prices still save/);
    assert.match(flat, /No sales yet\. Once runners buy, this shows what they paid and what was refunded\./);
  });

  it("shows what runners see only in a Paid gallery", () => {
    assert.match(squash(page), /\{mode === "paid" \? \( <section className="hm-pr-panel" aria-labelledby="runners-title">/);
  });

  it("styles the page only through hm-pr- classes, without transitions", () => {
    for (const selector of selectors(css)) assert.match(selector, /^\.hm(\.hm-pr\b| \.hm-pr-|-pr\b)/, selector);
    assert.doesNotMatch(css.replace(/\/\*[\s\S]*?\*\//g, ""), /transition|animation/);
    assert.match(page, /import "\.\/pricing\.css";/);
    assert.match(page, /<div className="hm hm-pr">/);
  });
});

describe("prices and fees helpers (P6-028)", () => {
  it("formats money with thousands commas and no .00", () => {
    assert.equal(money(pkr(2500)), "PKR 2,500");
    assert.equal(money({ minor: 125_050n, currency: "USD" }), "USD 1,250.50");
    assert.deepEqual(priceAmount({ priceMinor: "50000", currency: "PKR" }), pkr(500));
    assert.equal(priceAmount({ priceMinor: "-1", currency: "PKR" }), null);
    assert.equal(priceAmount(undefined), null);
  });

  it("offers the package from the same count the runner's gallery uses", () => {
    const cases: Array<[number, number]> = [[500, 2500], [600, 2500], [500, 400], [500, 500], [1, 0], [0, 100], [700, 7000], [333, 1000]];
    for (const [single, pkg] of cases) {
      const s = { productKind: "single_photo" as const, priceMinor: String(single * 100), currency: "PKR" };
      const p = { productKind: "all_event_photos" as const, priceMinor: String(pkg * 100), currency: "PKR" };
      const n = packageThreshold(BigInt(single * 100), BigInt(pkg * 100));
      for (let photos = 1; photos <= 25; photos += 1) {
        const offered = packageWorthOffering(p, s, photos);
        const beats = packageBeatsSelection({ single: s, package: p }, photos);
        if (n === null) {
          assert.equal(offered, false, `${single}/${pkg}/${photos}`);
        } else {
          assert.equal(offered, BigInt(photos) >= n, `offered ${single}/${pkg}/${photos}`);
          assert.equal(beats, BigInt(photos) >= n, `beats ${single}/${pkg}/${photos}`);
        }
      }
    }
  });

  it("says when the package is offered", () => {
    assert.equal(
      packageLine(pkr(500), pkr(2500)),
      "Costs the same as 5 single photos, so it is offered only to runners with 6 or more photos they don’t have yet. Once one ticks 6, their gallery says it costs less to buy all of them.",
    );
    assert.match(packageLine(pkr(600), pkr(2500)), /^Costs less than 5 single photos, so it is offered only to runners with 5 or more photos/);
    assert.match(packageLine(pkr(500), pkr(500)), /^Costs the same as 1 single photo, so it is offered only to runners with 2 or more/);
    assert.match(packageLine(pkr(500), pkr(400)), /^Costs less than one single photo, so every runner with a photo is offered it/);
    assert.equal(packageLine(pkr(0), pkr(400)), "Single photos cost nothing, so runners are never offered all their photos.");
    assert.equal(packageLine(pkr(500), null), "");
    assert.equal(packageLine(null, pkr(2500)), "");
    assert.equal(packageLine(pkr(500), { minor: 2500n, currency: "USD" }), "");
  });

  it("describes what runners see from the saved prices", () => {
    assert.deepEqual(runnerLines(pkr(500), pkr(2500)), [
      { when: "A runner with 5 or fewer photos they don’t own yet", text: "PKR 500 each" },
      { when: "With 6 or more they don’t own yet", text: "PKR 500 each, or all your photos for PKR 2,500" },
      { when: "Once they tick 6 or more", text: "Costs less: all your photos for PKR 2,500" },
    ]);
    assert.deepEqual(runnerLines(pkr(500), pkr(400)), [
      { when: "Any runner with a photo they don’t own yet", text: "PKR 500 each, or all your photos for PKR 400" },
      { when: "From the first photo they tick", text: "Costs less: all your photos for PKR 400" },
    ]);
    assert.equal(runnerLines(pkr(500), pkr(500))[0]?.when, "A runner with 1 or fewer photos they don’t own yet");
    assert.deepEqual(runnerLines(pkr(500), null), [{ when: null, text: "Tick the photos you want. PKR 500 each." }]);
    assert.deepEqual(runnerLines(null, pkr(2500)), [{ when: null, text: "All your photos for PKR 2,500, including any added later" }]);
    assert.deepEqual(runnerLines(null, null), [{ when: null, text: "Nothing to buy: runners see previews of their photos only." }]);
    assert.deepEqual(runnerLines(pkr(500), { minor: 2500n, currency: "USD" }), [
      { when: "Any runner with a photo they don’t own yet", text: "PKR 500 each, or all your photos for USD 25" },
    ]);
    assert.deepEqual(runnerLines(pkr(0), pkr(400)), [{ when: null, text: "Tick the photos you want. PKR 0 each." }]);
  });

  it("puts the price, the fee rule and selling in the strip", () => {
    assert.deepEqual(priceCell("paid", pkr(500), pkr(2500)), { n: "PKR 500", what: "Each photo", then: "Or PKR 2,500 for all of a runner’s photos." });
    assert.equal(priceCell("paid", pkr(500), null).then, "All of a runner’s photos isn’t for sale.");
    assert.deepEqual(priceCell("paid", null, pkr(2500)), { n: "PKR 2,500", what: "All of a runner’s photos", then: "Single photos aren’t for sale." });
    assert.deepEqual(priceCell("paid", null, null), { n: "None", what: "Nothing for sale yet", then: "Tick a product below and give it a price." });
    assert.deepEqual(priceCell("free", pkr(500), null), { n: "Free", what: "Not charged", then: "Your saved prices stay, for if you switch the gallery to Paid." });
    assert.deepEqual(priceCell("prepaid", null, null), { n: "Prepaid", what: "Not charged here", then: "Prices you save here apply if you switch the gallery to Paid." });

    assert.deepEqual(feeCell("paid"), { n: "20%", what: "Fotosho’s fee", then: "Of what each runner pays, after coupons." });
    for (const mode of ["free", "prepaid"] as const) {
      const cell = feeCell(mode);
      assert.equal(cell.n, "No fee");
      assert.equal(cell.then, "How Free and Prepaid galleries are charged is still to be decided.");
    }

    assert.deepEqual(sellingLine("paid", { on: true, currency: "PKR" }, true), { lead: "Selling is on", rest: "in PKR. The gallery is Paid, so runners buy at these prices.", link: "sales" });
    assert.deepEqual(sellingLine("paid", { on: true, currency: "PKR" }, false), { lead: "Selling is on", rest: "in PKR, but nothing is for sale: runners see previews of their photos only.", link: "sales" });
    assert.equal(sellingLine("paid", { on: false }, true).lead, "Selling is off.");
    assert.match(sellingLine("paid", { on: false }, true).rest, /^Runners can’t buy until you turn it on in Sales and refunds\./);
    assert.deepEqual(sellingLine("paid", null, true), { lead: null, rest: "Selling status didn’t load. Saving still checks it. The gallery is Paid, so runners buy at these prices.", link: "sales" });
    assert.equal(sellingLine("free", { on: true, currency: "PKR" }, true).link, "gallery-mode");
    assert.match(sellingLine("free", null, true).rest, /^The gallery is Free, so these prices aren’t charged/);
    assert.equal(sellingLine("prepaid", null, false).rest, "The gallery is Prepaid: photos come with the race entry and nothing is sold here.");
  });

  it("shows the fee rate and 'no other charges' only in a Paid gallery", () => {
    assert.deepEqual(feeSection("paid"), {
      note: "Taken from each sale. No other charges for this event.",
      rate: { n: "20%", what: "of what each runner pays, after coupons" },
      open: null,
    });
    assert.deepEqual(feeKey("paid").map((row) => row.term), ["20% of what the runner pays", "Refunds", "Free and prepaid galleries", "Nothing else"]);
    assert.equal(feeKey("paid").at(-1)?.detail, "No charge for uploads, photos or runners.");
    for (const mode of ["free", "prepaid"] as const) {
      const section = feeSection(mode);
      assert.equal(section.note, null, mode);
      assert.equal(section.rate, null, mode);
      assert.equal(section.open, "How Free and Prepaid galleries are charged is still to be decided.");
      const key = feeKey(mode);
      assert.deepEqual(key.map((row) => row.term), ["20% of what the runner pays", "Refunds", "Free and prepaid galleries"], mode);
      assert.doesNotMatch(JSON.stringify([section, key, feeCell(mode)]), /No other charges|No charge for uploads|Nothing else|20% of each|yours/);
    }
  });

  it("lists the sales as the API reports them, with no fee or yours row", () => {
    const rows = salesLedger({ currency: "PKR", paidOrders: 1284, salesMinor: "94800000", refundedMinor: "2500000", netMinor: "92300000" });
    assert.deepEqual(rows, [
      { label: "Paid by runners, 1,284 orders", value: "PKR 948,000" },
      { label: "Refunded", value: "−PKR 25,000" },
      { label: "Net sales", value: "PKR 923,000" },
    ]);
    const one = salesLedger({ currency: "USD", paidOrders: 1, salesMinor: "1250", refundedMinor: "0", netMinor: "1250" });
    assert.deepEqual(one.map((row) => row.value), ["USD 12.50", "USD 0", "USD 12.50"]);
    assert.equal(one[0]?.label, "Paid by runners, 1 order");
  });
});
