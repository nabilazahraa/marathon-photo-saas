import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { buyOutcome } from "../src/lib/gallery-shop.ts";
import { relaySimulatorPost } from "../src/lib/payment-simulator-relay.ts";
import { paymentApiOrigin, paymentForm, safePaymentUrl, type CheckoutResult, type Order, type OrderCreated } from "../src/lib/orders.ts";
import {
  cannotContinue,
  leavingKey,
  RETURN_MAX_WAITS,
  returnPath,
  returnStep,
  shouldLeaveNow,
  waitFrom,
} from "../src/lib/payment-return.ts";

const cwd = fileURLToPath(new URL("..", import.meta.url));
const ORDER_ID = "30000000-0000-4000-8000-000000000001";
const API = "https://abcdefghij.execute-api.us-east-1.amazonaws.com";
const PAGE = "/v1/payment-simulator/Ecommerce/api/Transaction/PostTransaction";
const FIELDS = { MERCHANT_ID: "platform:x", TOKEN: "pfs1.a.b", TXNAMT: "500.00", BASKET_ID: "b", Transaction_Instrument: "" };
const checkout = (extra: Partial<CheckoutResult> = {}): CheckoutResult => ({
  orderId: ORDER_ID,
  state: "awaiting_payment",
  paymentUrl: PAGE,
  paymentFields: FIELDS,
  ...extra,
});
const order = (state: Order["state"]): Order => ({
  id: ORDER_ID,
  orderReference: "MP-0001",
  state,
  currency: "PKR",
  totalMinor: "50000",
  createdAt: "2026-12-11T10:00:00Z",
  paidAt: null,
  items: [],
});

/** Normalise line endings so source checks pass on a CRLF checkout too. */
const source = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8").replace(/\r\n/g, "\n");

describe("payment form (P5-012)", () => {
  it("posts the simulation's form to this site, which relays it, and keeps every field as given", () => {
    assert.deepEqual(paymentForm(checkout(), API), { action: PAGE, fields: Object.entries(FIELDS) });
    assert.deepEqual(paymentForm(checkout(), `${API}/`)?.action, PAGE);
    for (const local of ["http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000"]) {
      assert.equal(paymentApiOrigin(local), local);
      assert.equal(paymentForm(checkout(), local)?.action, PAGE);
    }
    // Only the simulation's own pages, never another path on this site.
    for (const paymentUrl of ["/participant/orders", "/v1/payment-simulator/../x", "/v1/payment-simulator/a?b=1", "/v1/other"]) {
      assert.equal(paymentForm(checkout({ paymentUrl }), API), null, paymentUrl);
    }
    for (const base of ["http://api.example.invalid", "https://user:pw@api.example.invalid", "not a url"]) {
      assert.equal(paymentForm(checkout(), base), null, base);
    }
  });

  it("accepts a real gateway's https page and nothing else", () => {
    const real = "https://ipg1.apps.net.pk/Ecommerce/api/Transaction/PostTransaction";
    assert.equal(paymentForm(checkout({ paymentUrl: real }), API)?.action, real);
    for (const paymentUrl of [
      "http://ipg1.apps.net.pk/pay",
      "javascript:alert(1)",
      "//evil.example.invalid/pay",
      "/\\evil.example.invalid/pay",
      "https://user:pw@pay.example.invalid/",
      "pay",
      "",
      null,
    ]) {
      assert.equal(paymentForm(checkout({ paymentUrl }), API), null, String(paymentUrl));
    }
    // A page on our own API needs the API address.
    assert.equal(paymentForm(checkout(), null), null);
  });

  it("refuses a form it cannot post exactly", () => {
    assert.equal(paymentForm(checkout({ paymentFields: null }), API), null);
    assert.equal(paymentForm(checkout({ paymentFields: {} }), API), null);
    assert.equal(paymentForm(checkout({ state: "paid" }), API), null);
    assert.equal(paymentForm(checkout({ paymentFields: { "bad name": "x" } }), API), null);
    assert.equal(paymentForm(checkout({ paymentFields: { "x\"><script>": "x" } }), API), null);
    assert.equal(paymentForm(checkout({ paymentFields: { A: 1 as unknown as string } }), API), null);
    assert.equal(paymentForm(checkout({ paymentFields: { A: "x".repeat(4097) } }), API), null);
    const many = Object.fromEntries(Array.from({ length: 65 }, (_, n) => [`F${n}`, "x"]));
    assert.equal(paymentForm(checkout({ paymentFields: many }), API), null);
  });

  it("is never followed as a plain link, and buying goes through the hand-off page", () => {
    assert.equal(safePaymentUrl(checkout({ paymentUrl: "https://pay.example.invalid/x" })), null);
    assert.equal(safePaymentUrl(checkout({ paymentFields: null, paymentUrl: "https://pay.example.invalid/x" })), "https://pay.example.invalid/x");
    const created = { galleryMode: "paid", order: order("pending"), accessGranted: false, ownedPhotoOverlap: [], supersededOrderIds: [] } as OrderCreated;
    assert.deepEqual(buyOutcome(created, checkout()), { go: "payment", url: `/participant/orders/${ORDER_ID}/pay` });
  });
});

describe("payment return (P5-012)", () => {
  it("reads nothing on the first arrival from the gateway and moves to a clean address", () => {
    const fromGateway = { err_code: "000", transaction_id: "SIM1", validation_hash: "abc", basket_id: "b" };
    assert.equal(waitFrom(fromGateway), null);
    assert.deepEqual(returnStep(ORDER_ID, waitFrom(fromGateway), undefined), { show: "bounce", next: returnPath(ORDER_ID, 0) });
    assert.equal(returnPath(ORDER_ID, 0), `/participant/orders/${ORDER_ID}/return?wait=0`);
    // A wait that is not ours is a first arrival too; nothing the gateway sent is carried on.
    for (const wait of ["-1", "1.5", "abc", "1e3", "0000", ["1", "2"], undefined, ""]) {
      assert.equal(waitFrom({ wait }), null, String(wait));
    }
    assert.equal(waitFrom({ wait: "0" }), 0);
    assert.equal(waitFrom({ wait: "29", err_code: "000" }), 29);
    // Even with an order in hand, the first arrival only bounces.
    assert.deepEqual(returnStep(ORDER_ID, null, order("paid")), { show: "bounce", next: returnPath(ORDER_ID, 0) });
  });

  it("waits for the confirmation, then stops refreshing", () => {
    assert.deepEqual(returnStep(ORDER_ID, 0, order("awaiting_payment")), { show: "confirming", next: returnPath(ORDER_ID, 1) });
    assert.deepEqual(returnStep(ORDER_ID, RETURN_MAX_WAITS - 1, order("awaiting_payment")), {
      show: "confirming",
      next: returnPath(ORDER_ID, RETURN_MAX_WAITS),
    });
    assert.deepEqual(returnStep(ORDER_ID, RETURN_MAX_WAITS, order("awaiting_payment")), { show: "still_confirming" });
    assert.deepEqual(returnStep(ORDER_ID, 999, order("awaiting_payment")), { show: "still_confirming" });
  });

  it("says paid only when the API says the order is paid", () => {
    assert.deepEqual(returnStep(ORDER_ID, 3, order("paid")), { go: "gallery", notice: "paid" });
    assert.deepEqual(returnStep(ORDER_ID, 0, order("failed")), { go: "gallery", notice: "payment_not_completed" });
    assert.deepEqual(returnStep(ORDER_ID, 0, order("cancelled")), { go: "gallery", notice: "payment_cancelled" });
    for (const state of ["pending", "refunded", "partially_refunded"] as const) {
      assert.deepEqual(returnStep(ORDER_ID, 0, order(state)), { go: "gallery", notice: null });
    }
    assert.deepEqual(returnStep(ORDER_ID, 0, null), { show: "unavailable" });
  });

  it("hands over by itself once per tab per order", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => void store.set(key, value) };
    assert.equal(shouldLeaveNow(storage, ORDER_ID), true);
    assert.equal(store.get(leavingKey(ORDER_ID)), "1");
    assert.equal(shouldLeaveNow(storage, ORDER_ID), false);
    assert.equal(shouldLeaveNow(storage, "30000000-0000-4000-8000-000000000002"), true);
    // Blocked storage never stops the hand-off.
    assert.equal(shouldLeaveNow(null, ORDER_ID), true);
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    assert.equal(shouldLeaveNow(broken, ORDER_ID), true);
  });
});

function render(script: string, props: unknown, env: Record<string, string> = {}): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", script, JSON.stringify(props)], {
    cwd,
    encoding: "utf8",
    env: { ...process.env, ...env },
  });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("payment pages (P5-012)", () => {
  it("renders the gateway form with every field and a button that works without scripts", () => {
    const html = render(
      `
      import { createElement } from "react";
      import { renderToStaticMarkup } from "react-dom/server";
      import { LeavingView } from "./src/app/participant/orders/[orderId]/pay/LeavingView.tsx";
      process.stdout.write(renderToStaticMarkup(createElement(LeavingView, JSON.parse(process.argv[1]))));
    `,
      { orderId: ORDER_ID, action: `${API}${PAGE}`, fields: [["TOKEN", "pfs1.a.b"], ["TXNAMT", "500.00"], ["SUCCESS_URL", "https://shop.example.invalid/r?a=1&b=\"2\""]], label: "2 photos", total: "PKR 500.00", galleryHref: "/events/e/me" },
    );
    assert.ok(html.includes(`<form action="${API}${PAGE}" method="post">`));
    assert.match(html, /<input type="hidden" name="TOKEN" value="pfs1\.a\.b"\/>/);
    assert.match(html, /<input type="hidden" name="TXNAMT" value="500\.00"\/>/);
    // Values are escaped, never markup.
    assert.match(html, /name="SUCCESS_URL" value="https:\/\/shop\.example\.invalid\/r\?a=1&amp;b=&quot;2&quot;"/);
    assert.match(html, /<button type="submit" class="hm-btn hm-btn--primary">Continue to payment<\/button>/);
    assert.match(html, /PKR 500\.00/);
    assert.match(html, /href="\/events\/e\/me"/);
  });

  it("keeps form-action to this site, whatever the build's settings", () => {
    const policy = (env: Record<string, string>) =>
      render(
        `
        const { default: config } = await import("./next.config.ts");
        const rules = await config.headers();
        process.stdout.write(rules[0].headers.find((header) => header.key === "Content-Security-Policy").value);
      `,
        null,
        { MARATHON_COGNITO_DOMAIN: "", ...env },
      );
    for (const env of [
      { MARATHON_ENVIRONMENT: "development", MARATHON_API_BASE_URL: API },
      { MARATHON_ENVIRONMENT: "production", MARATHON_API_BASE_URL: API },
      { MARATHON_ENVIRONMENT: "", MARATHON_API_BASE_URL: "" },
    ]) {
      assert.match(policy(env), /form-action 'self'; object-src 'none'$/, JSON.stringify(env));
    }
  });

  it("gives the relayed pretend-PayFast pages a policy with no script, after the site-wide rule", () => {
    const rules = render(
      `
      const { default: config } = await import("./next.config.ts");
      process.stdout.write(JSON.stringify(await config.headers()));
    `,
      null,
      { MARATHON_COGNITO_DOMAIN: "" },
    );
    const list = JSON.parse(rules) as Array<{ source: string; headers: Array<{ key: string; value: string }> }>;
    const site = list.findIndex((rule) => rule.source === "/:path*");
    const pages = list.findIndex((rule) => rule.source === "/v1/payment-simulator/:path*");
    // Later rules win for the same header, so the simulator's comes after the site's.
    assert.ok(site >= 0 && pages > site);
    const policy = list[pages]!.headers.find((header) => header.key === "Content-Security-Policy")?.value ?? "";
    assert.match(policy, /^default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'$/);
    assert.equal(list[pages]!.headers.find((header) => header.key === "Cache-Control")?.value, "no-store");
  });

  it("says a payment cannot be continued instead of showing test buttons on a development stack", () => {
    assert.equal(cannotContinue(true, false, "development"), true);
    assert.equal(cannotContinue(true, true, "development"), false);
    assert.equal(cannotContinue(false, false, "development"), false);
    // Elsewhere (automated tests with the free adapter) the test payment page stays.
    assert.equal(cannotContinue(true, false, "test"), false);
    assert.equal(cannotContinue(true, false, undefined), false);
    const page = source("../src/app/participant/orders/[orderId]/pay/page.tsx");
    assert.match(page, /const stuck = cannotContinue\(order\?\.state === "awaiting_payment", form !== null, process\.env\.MARATHON_ENVIRONMENT\);/);
    assert.match(page, /\) : stuck \? \(\n\s+<section className="hm-co-state" aria-labelledby="stuck-title">/);
  });


  it("relays only the simulation's two form posts, only on a development stack, with nothing but the form", async () => {
    const WEB = "https://shop.example.invalid";
    const env = { MARATHON_ENVIRONMENT: "development", MARATHON_API_BASE_URL: API, MARATHON_WEB_ORIGIN: WEB };
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const answer = (response: Response) =>
      (async (url: string | URL | Request, init?: RequestInit) => {
        calls.push({ url: String(url), init: init ?? {} });
        return response;
      }) as typeof fetch;
    const post = (body = "TOKEN=t&choice=paid", headers: Record<string, string> = {}) =>
      new Request(`${WEB}/v1/payment-simulator/decision`, {
        method: "POST",
        body,
        headers: { "content-type": "application/x-www-form-urlencoded", cookie: "session=secret", ...headers },
      });
    const page = new Response("<html>page</html>", {
      status: 200,
      headers: { "content-type": "text/html; charset=utf-8", "content-security-policy": "default-src 'none'", "set-cookie": "x=1" },
    });
    const shown = await relaySimulatorPost(post(), ["Ecommerce", "api", "Transaction", "PostTransaction"], env, answer(page));
    assert.equal(shown.status, 200);
    assert.equal(await shown.text(), "<html>page</html>");
    assert.equal(shown.headers.get("content-security-policy"), "default-src 'none'");
    assert.equal(shown.headers.get("set-cookie"), null);
    assert.equal(shown.headers.get("cache-control"), "no-store");
    assert.equal(calls[0]!.url, `${API}/v1/payment-simulator/Ecommerce/api/Transaction/PostTransaction`);
    assert.equal(calls[0]!.init.redirect, "manual");
    // Only the form and its type go to the API: never the runner's cookie.
    assert.deepEqual(calls[0]!.init.headers, { "content-type": "application/x-www-form-urlencoded" });
    assert.equal(new TextDecoder().decode(calls[0]!.init.body as Uint8Array), "TOKEN=t&choice=paid");
    // The 303 back to this site's return page is passed on; one elsewhere is not.
    const back = `${WEB}/participant/orders/${ORDER_ID}/return?err_code=000`;
    const redirected = await relaySimulatorPost(post(), ["decision"], env, answer(new Response(null, { status: 303, headers: { location: back } })));
    assert.equal(redirected.status, 303);
    assert.equal(redirected.headers.get("location"), back);
    const away = await relaySimulatorPost(post(), ["decision"], env, answer(new Response(null, { status: 303, headers: { location: "https://evil.example.invalid/" } })));
    assert.equal(away.status, 502);
    assert.equal(away.headers.get("location"), null);
    // Refused before anything is sent.
    calls.length = 0;
    const ok = answer(page);
    assert.equal((await relaySimulatorPost(post(), ["decision"], { ...env, MARATHON_ENVIRONMENT: "production" }, ok)).status, 404);
    assert.equal((await relaySimulatorPost(post(), ["decision"], { ...env, MARATHON_API_BASE_URL: "" }, ok)).status, 404);
    assert.equal((await relaySimulatorPost(post(), ["next-refund"], env, ok)).status, 404);
    assert.equal((await relaySimulatorPost(post(), ["..", "admin"], env, ok)).status, 404);
    assert.equal((await relaySimulatorPost(post("{}", { "content-type": "application/json" }), ["decision"], env, ok)).status, 415);
    assert.equal((await relaySimulatorPost(post("x".repeat(20000)), ["decision"], env, ok)).status, 413);
    assert.equal(calls.length, 0);
    // An API that cannot be reached.
    const down = (async () => {
      throw new Error("refused");
    }) as typeof fetch;
    assert.equal((await relaySimulatorPost(post(), ["decision"], env, down)).status, 502);
  });

  it("the return page reads the order from the API and never the gateway's address", () => {
    const page = source("../src/app/participant/orders/[orderId]/return/page.tsx");
    assert.match(page, /const wait = waitFrom\(await searchParams\);/);
    // The only use of the address is the wait counter; the order is loaded after the bounce.
    assert.equal(page.match(/searchParams/g)?.length, 3);
    assert.match(page, /returnStep\(orderId, wait, wait === null \? undefined : await loadOrder\(orderId\)\)/);
    assert.doesNotMatch(page, /err_code|validation_hash|transaction_id/);
    assert.match(page, /<meta httpEquiv="refresh" content=\{`0;url=\$\{step\.next\}`\} \/>/);
    assert.match(page, /robots: \{ index: false \}/);
  });

  it("the payment page asks for the same payment's form and falls back to the order", () => {
    const page = source("../src/app/participant/orders/[orderId]/pay/page.tsx");
    assert.match(page, /if \(order\.state === "awaiting_payment"\) \{\n\s+const checkout = await orders\.checkout\(order\.id\);/);
    assert.match(page, /form = paymentForm\(checkout, readConfig\(\)\.apiBaseUrl\);/);
    assert.match(page, /order && form && order\.state === "awaiting_payment" \? \(\n\s+<LeavingView/);
  });
});
