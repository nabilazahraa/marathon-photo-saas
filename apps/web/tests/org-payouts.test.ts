import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  PAYOUT_LIST_LIMIT,
  barShares,
  isBelowZero,
  lastPayout,
  money,
  owedNote,
  paidOnLabel,
  paidOutTotals,
} from "../src/lib/org-payouts.ts";
import type { Balance, Payout } from "../src/lib/payouts.ts";

// P6-034: the organization Payouts page from the approved round 30 boards (StaffOrgPayouts-lp90,
// StaffOrgPayoutsTwo-yzya, StaffOrgPayoutsStates-zmvs). Display only: every figure is one the
// API returns, in its own currency. The boards' 20% lines (tagged New) are not built: the code
// still invoices photo fees separately.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/(org)/payouts";
const page = read(`${DIR}/page.tsx`);
const css = read(`${DIR}/payouts.css`);
const squash = (s: string) => s.replace(/\s+/g, " ");

const balance = (over: Partial<Balance> = {}): Balance => ({
  currency: "PKR",
  salesMinor: "10000000",
  refundedMinor: "400000",
  paidOutMinor: "7000000",
  balanceMinor: "2600000",
  pendingRefundMinor: "60000",
  ...over,
});
const payout = (n: number, over: Partial<Payout> = {}): Payout => ({
  id: `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`,
  currency: "PKR",
  amountMinor: "100000",
  paidOn: "2026-12-15",
  transferReference: `REF-TEST-${n}`,
  createdAt: "2026-12-15T10:00:00Z",
  ...over,
});

describe("payout display helpers", () => {
  it("formats money exactly, whole units unless there are cents, with a minus below zero", () => {
    assert.equal(money("92300000", "PKR"), "PKR 923,000");
    assert.equal(money("150005", "PKR"), "PKR 1,500.05");
    assert.equal(money("0", "USD"), "USD 0");
    assert.equal(money("-400000", "PKR"), "−PKR 4,000");
    assert.equal(money("99999999999999999", "PKR"), "PKR 999,999,999,999,999.99");
  });

  it("reads below-zero balances", () => {
    assert.equal(isBelowZero("-1"), true);
    assert.equal(isBelowZero("0"), false);
    assert.equal(isBelowZero("5"), false);
  });

  it("labels paid-on days without a timezone shift and leaves odd values as sent", () => {
    assert.equal(paidOnLabel("2026-12-15"), "15 Dec 2026");
    assert.equal(paidOnLabel("2026-01-01"), "1 Jan 2026");
    assert.equal(paidOnLabel("soon"), "soon");
  });

  it("takes the newest payout as the API orders them", () => {
    assert.equal(lastPayout([]), null);
    assert.equal(lastPayout([payout(2), payout(1)])?.id, payout(2).id);
  });

  it("sizes the bar from paid out and the balance, and draws none below zero or with nothing sold", () => {
    assert.deepEqual(barShares(balance()), { paid: 72.91, owed: 27.09 });
    assert.deepEqual(barShares(balance({ paidOutMinor: "0", balanceMinor: "300" })), { paid: 0, owed: 100 });
    assert.equal(barShares(balance({ balanceMinor: "-400000" })), null);
    assert.equal(barShares(balance({ paidOutMinor: "0", balanceMinor: "0" })), null);
  });

  it("explains the owed figure without any fee", () => {
    assert.equal(owedNote(balance()), "After refunds and payouts");
    assert.equal(owedNote(balance({ balanceMinor: "0" })), "Nothing owed right now");
    assert.match(owedNote(balance({ balanceMinor: "-1" })), /comes off your next payout/);
  });

  it("totals payouts from the API's own per-currency figure, skipping currencies with none", () => {
    assert.deepEqual(
      paidOutTotals([balance(), balance({ currency: "USD", paidOutMinor: "0" }), balance({ currency: "EUR", paidOutMinor: "90000" })]),
      [{ currency: "PKR", minor: "7000000" }, { currency: "EUR", minor: "90000" }],
    );
    assert.equal(PAYOUT_LIST_LIMIT, 200);
  });
});

describe("payouts page", () => {
  it("keeps the billing gate and the one read", () => {
    assert.match(page, /requireOrg\(\(await params\)\.orgId, "billing"\)/);
    assert.match(page, /client\.get<OrganizerPayouts>\(`\/v1\/organizer\/organizations\/\$\{org\.id\}\/payouts`\)/);
    assert.equal(page.match(/client\.(get|post|put|patch|delete)/g)?.length, 1);
    assert.doesNotMatch(page, /<form|action=|"use server"/);
  });

  it("has no lime button and no button at all", () => {
    assert.doesNotMatch(page, /hm-btn|<button/);
  });

  it("shows no fee amount, split or New tag, and says the fee comes off payouts (owner decision, 22 Dec 2026)", () => {
    assert.doesNotMatch(page, /20%|\b0\.2\b|\* ?20|80%|tag--new|>New</);
    assert.match(squash(page), /fotosho takes its \{FEE_PERCENT\}% fee off when it pays you\./);
    assert.match(page, /<dt>Fotosho’s fee<\/dt><dd>\{FEE_PERCENT\}% of each sale, taken off when fotosho pays you\. The amounts on this page are before the fee\.<\/dd>/);
    assert.doesNotMatch(page, /invoiced separately/i);
  });

  it("carries the board wording it builds", () => {
    const text = squash(page);
    for (const phrase of [
      "What fotosho owes {org.name} before its fee, and every transfer made so far.",
      "Where your money stands",
      "Owed to you in ${balance.currency}",
      "Last payout",
      "How your balance adds up",
      "Your ${balance.currency} balance",
      "All your events together, since your first sale. In {balance.currency}.",
      "Runners paid",
      "Refunds the payment provider confirmed",
      "Paid out to you",
      "Still owed to you",
      "Refunds in progress",
      "Payouts to you",
      "Newest first. Check each bank reference against your statement.",
      "Paid out in all",
      "No payouts yet",
      "Fotosho pays by bank transfer and records each payout here with the bank’s reference.",
      "No sales yet",
      "Your balance appears here after the first runner pays. Turn selling on from an event’s Sales page.",
      "How payouts work",
      "Owners, admins and billing members.",
    ]) {
      assert.ok(text.includes(phrase), phrase);
    }
  });

  it("shows each currency on its own and never converts", () => {
    assert.match(page, /data\.balances\.map\(\(balance\) => <BalanceSection/);
    assert.doesNotMatch(page, /\b(rates?|convert\w*|exchange)\b/i);
  });

  it("shows transfer references as sent and no bank account details", () => {
    assert.match(page, /\{payout\.transferReference\}/);
    assert.doesNotMatch(page, /iban|accountNumber|account_number/i);
  });
});

describe("payouts.css", () => {
  it("keeps to the hm- system: prefixed selectors, tokens, no animation or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 20);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing: (?!0;)/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b/i, "colours come from tokens");
    assert.match(plain, /:focus-visible/);
  });
});
