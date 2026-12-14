import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { amountInput, currencyChoices, DEFAULT_CURRENCY, MAX_PRICE_MINOR, parseAmount, PRICE_CURRENCIES } from "../src/lib/money.ts";

test("typed amounts become minor units", () => {
  assert.equal(parseAmount("500"), 50_000);
  assert.equal(parseAmount(" 5000 "), 500_000);
  assert.equal(parseAmount("1,250.50"), 125_050);
  assert.equal(parseAmount("1 250.5"), 125_050);
  assert.equal(parseAmount("0"), 0);
  assert.equal(parseAmount("0.99"), 99);
  assert.equal(parseAmount(""), null);
  assert.equal(parseAmount("   "), null);
  for (const bad of ["-5", "5.999", "1,25", "abc", "5e3", "500.", ".5", "PKR 500", "Infinity", "12,34,567"]) {
    assert.equal(parseAmount(bad), "invalid", bad);
  }
  assert.equal(parseAmount("10000000"), MAX_PRICE_MINOR);
  assert.equal(parseAmount("10000000.01"), "too_large");
  assert.equal(parseAmount("99999999999999999999"), "too_large");
});

test("stored prices show as plain amounts", () => {
  assert.equal(amountInput("50000"), "500");
  assert.equal(amountInput("125050"), "1250.50");
  assert.equal(amountInput("99"), "0.99");
  assert.equal(amountInput(0), "0");
  for (const text of ["500", "1250.50", "0.99", "7"]) assert.equal(amountInput(parseAmount(text) as number), text);
});

test("one currency for the price list, PKR by default, keeping one already in use", () => {
  assert.equal(DEFAULT_CURRENCY, "PKR");
  assert.deepEqual(currencyChoices("PKR"), [...PRICE_CURRENCIES]);
  assert.deepEqual(currencyChoices("CAD").at(-1), "CAD");
  assert.deepEqual(currencyChoices("bad"), [...PRICE_CURRENCIES]);
});

test("the pricing page asks for amounts, one currency and a tick per product", () => {
  const dir = "../src/app/dashboard/o/[orgId]/events/[eventId]/";
  const form = readFileSync(new URL(`${dir}pricing/PricingForm.tsx`, import.meta.url), "utf8");
  const page = readFileSync(new URL(`${dir}pricing/page.tsx`, import.meta.url), "utf8");
  const actions = readFileSync(new URL(`${dir}actions.ts`, import.meta.url), "utf8");
  assert.doesNotMatch(form + page, /Amount in minor units|Currency code|smallest currency unit/);
  assert.match(form, /name="currency"/);
  assert.match(form, /name=\{`\$\{row\.field\}Offered`\}/);
  assert.match(form, /name=\{`\$\{row\.field\}Amount`\}/);
  // The action reads the same fields: one currency, a tick and an amount per product.
  assert.match(actions, /currency\(form, "currency"\)/);
  assert.match(actions, /`\$\{prefix\}Offered`/);
  assert.match(actions, /`\$\{prefix\}Amount`/);
  assert.match(actions, /parseAmount\(/);
});

test("the browser's amount pattern accepts what the server accepts", () => {
  const form = readFileSync(new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/pricing/PricingForm.tsx", import.meta.url), "utf8");
  const source = /pattern="([^"]+)"/.exec(form)?.[1];
  assert.ok(source);
  // Browsers anchor the pattern to the whole value and compile it with the v flag.
  const pattern = new RegExp(`^(?:${source})$`, "v");
  for (const text of ["500", " 500 ", "1,250.50", "1 250", "0.99", "10000001"]) {
    assert.equal(pattern.test(text), parseAmount(text) !== "invalid" && parseAmount(text) !== null, text);
  }
  for (const text of ["12,50", "-5", ".5", "500.", "abc"]) assert.equal(pattern.test(text), false, text);
});

test("the currency can always be chosen, and the page says when saving moves selling", () => {
  const dir = "../src/app/dashboard/o/[orgId]/events/[eventId]/";
  const form = readFileSync(new URL(`${dir}pricing/PricingForm.tsx`, import.meta.url), "utf8");
  const page = readFileSync(new URL(`${dir}pricing/page.tsx`, import.meta.url), "utf8");
  const sales = readFileSync(new URL(`${dir}sales/page.tsx`, import.meta.url), "utf8");
  assert.match(page, /\/payments`\)\.catch\(\(\) => null\)/);
  assert.doesNotMatch(form, /type="hidden" name="currency"/);
  assert.match(form, /<select name="currency"/);
  assert.match(form, /selling && savedCurrencies\.some\(\(saved\) => saved !== code\)/);
  assert.match(form, /selling && sellingCurrency && sellingCurrency !== code/);
  assert.match(page, /payments\?\.enabled && payments\.currency/);
  // The Sales page offers a list that starts at the prices' currency.
  assert.match(sales, /<select name="currency" defaultValue=\{sellIn\}>/);
  assert.match(sales, /prices\?\.items\[0\]\?\.currency \?\? selling\.currency/);
});
