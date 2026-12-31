import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import type { FetchLike } from "../src/lib/api-client.ts";
import { helpOrders } from "../src/lib/help-orders.ts";
import type { OrderList } from "../src/lib/orders.ts";
import type { ParticipantApi } from "../src/lib/participant-auth.ts";
import { HELP_PLACES, SUPPORT_TOPICS } from "../src/lib/support-form.ts";
import { sendHelpMessage } from "../src/lib/support.ts";

// P6-063: the Help panel and the message form (canvas 'Help panel and message form').
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const EVENT = "13000000-0000-4000-8000-000000000001";
const EMAIL = "runner@example.invalid";

function api(respond: () => Response | Promise<Response>) {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return respond();
  };
  const config: ParticipantApi = { baseUrl: "http://api.internal/", webOrigin: "https://web.invalid", proxySecret: "s".repeat(32), clientSource: "192.0.2.7", fetchImpl };
  return { calls, config };
}

function form(fields: Record<string, string> = {}): FormData {
  const data = new FormData();
  for (const [name, value] of Object.entries({ email: EMAIL, topic: "payment", message: "Only one photo has a button.", ...fields })) data.set(name, value);
  return data;
}
const ok = () => new Response(null, { status: 204 });

describe("sending a help message", () => {
  it("posts only known fields, with the site's Origin and the sender's proven address", async () => {
    const { calls, config } = api(ok);
    const state = await sendHelpMessage(config, form({ eventId: EVENT, order: "FS-1", event: "Sea View\n10K", bib: " 42 ", extra: "x", message: "one\r\ntwo" }));
    assert.equal(state.status, "sent");
    assert.equal(state.values.email, EMAIL);
    assert.equal(calls.length, 1);
    assert.equal(calls[0]!.url, "http://api.internal/v1/support/messages");
    const headers = new Headers(calls[0]!.init.headers);
    assert.equal(headers.get("Origin"), "https://web.invalid");
    assert.equal(headers.get("X-Marathon-Client-Source"), "192.0.2.7");
    assert.deepEqual(JSON.parse(String(calls[0]!.init.body)), {
      email: EMAIL, topic: "payment", message: "one\ntwo", eventId: EVENT, eventName: "Sea View 10K", bibNumber: "42", orderReference: "FS-1",
    });
  });

  it("sends an order only for a payment question and drops an event id that is not one", async () => {
    const { calls, config } = api(ok);
    await sendHelpMessage(config, form({ topic: "photos", order: "FS-1", eventId: "../admin" }));
    assert.deepEqual(JSON.parse(String(calls[0]!.init.body)), { email: EMAIL, topic: "photos", message: "Only one photo has a button." });
  });

  it("asks for what is missing, keeps what was typed and sends nothing", async () => {
    const { calls, config } = api(ok);
    const state = await sendHelpMessage(config, form({ email: "runner@", topic: "", message: " \n " }));
    assert.equal(state.status, "invalid");
    assert.deepEqual(state.errors, { email: "Enter an email address like name@example.com.", topic: "Choose what it is about.", message: "Tell us what happened." });
    assert.equal(state.values.email, "runner@");
    for (const topic of ["constructor", "__proto__", "refund"]) assert.ok((await sendHelpMessage(config, form({ topic }))).errors.topic, topic);
    for (const email of ["a b@example.invalid", "a@example.invalid,b@example.invalid", "a@localhost", "ä@example.invalid"]) {
      assert.ok((await sendHelpMessage(config, form({ email }))).errors.email, email);
    }
    assert.equal(calls.length, 0);
  });

  it("never says sent when it was not", async () => {
    for (const [status, expected] of [[429, "limited"], [503, "failed"], [422, "failed"], [403, "failed"], [200, "failed"]] as const) {
      const state = await sendHelpMessage(api(() => new Response(null, { status })).config, form());
      assert.equal(state.status, expected, String(status));
      assert.equal(state.values.message, "Only one photo has a button.");
    }
    assert.equal((await sendHelpMessage(api(() => { throw new Error("down"); }).config, form())).status, "failed");
    assert.equal((await sendHelpMessage(null, form())).status, "failed");
    // A send that took too long may have arrived, so it is not called unsent.
    const slow = api(() => { throw new DOMException("slow", "TimeoutError"); });
    assert.equal((await sendHelpMessage(slow.config, form())).status, "unsure");
    const trapped = api(ok);
    assert.equal((await sendHelpMessage(trapped.config, form({ website: "https://spam.invalid" }))).status, "failed");
    assert.equal(trapped.calls.length, 0);
  });

  it("turns pasted spaces into plain ones and keeps the joiners Urdu needs", async () => {
    const { calls, config } = api(ok);
    await sendHelpMessage(config, form({ event: "Karachi\u00a0Marathon\u200b", bib: "\u0645\u06cc\u200c\u0631" }));
    const body = JSON.parse(String(calls[0]!.init.body)) as Record<string, string>;
    assert.equal(body.eventName, "Karachi Marathon");
    assert.equal(body.bibNumber, "\u0645\u06cc\u200c\u0631");
  });

  it("uses the API's own rules for topics, the address and the lengths", () => {
    const schema = readFileSync(new URL("../../api/src/marathon_api/schemas_support.py", import.meta.url), "utf8");
    assert.ok(schema.includes(`Literal[${Object.keys(SUPPORT_TOPICS).map((key) => `"${key}"`).join(", ")}]`));
    const pattern = schema.match(/EMAIL_PATTERN = r"(.+)"/)![1]!;
    assert.ok(read("src/lib/support.ts").includes(`const EMAIL = /${pattern}/;`));
    assert.match(schema, /message: str = Field\(min_length=1, max_length=4000\)/);
    const router = readFileSync(new URL("../../api/src/marathon_api/routers/support.py", import.meta.url), "utf8");
    for (const [key, label] of Object.entries(SUPPORT_TOPICS)) assert.ok(router.includes(`"${key}": "${label}"`), label);
  });
});

describe("the runner's orders in the form", () => {
  it("are listed newest first by what they were, never by an internal id", () => {
    const order = (orderReference: string, createdAt: string, photos: number) => ({
      id: `internal-${orderReference}`, orderReference, state: "paid", currency: "PKR", totalMinor: String(photos * 50000), createdAt, paidAt: null,
      items: Array.from({ length: photos }, (_, n) => ({ productKind: "single_photo", photoId: `p${n}` })),
    });
    const list = { orders: [order("A", "2026-12-13T10:00:00Z", 1), order("B", "2026-12-14T10:00:00Z", 2)] } as unknown as OrderList;
    assert.deepEqual(helpOrders(list), [
      { reference: "B", label: "2 photos, PKR 1000.00, 14 Dec 2026" },
      { reference: "A", label: "1 photo, PKR 500.00, 13 Dec 2026" },
    ]);
    assert.deepEqual(helpOrders(null), []);
  });
});

function render(place: string, orders: unknown[] = []): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createRequire, registerHooks } from "node:module";
    import { pathToFileURL } from "node:url";
    const reactUrl = pathToFileURL(createRequire(pathToFileURL(process.cwd() + "/").href).resolve("react")).href;
    registerHooks({
      resolve(s, c, next) { return s === "next/link" ? { url: "stub:link", shortCircuit: true } : s.endsWith(".css") ? { url: "stub:css", shortCircuit: true } : next(s, c); },
      load(u, c, next) {
        if (u === "stub:css") return { format: "module", source: "", shortCircuit: true };
        if (u === "stub:link") return { format: "module", shortCircuit: true, source: 'import { createElement } from "' + reactUrl + '"; export default (p) => createElement("a", p);' };
        return next(u, c);
      },
    });
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { HelpPanel } = await import("./src/components/HelpPanel.tsx");
    const [place, orders] = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(HelpPanel, { place, orders, event: { id: "${EVENT}", name: "City Half" }, action: async (s) => s })));
  `, JSON.stringify([place, orders])], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("the Help panel", () => {
  it("shows that page's answers, the message button, WhatsApp and all answers", () => {
    for (const [place, { answers, back }] of Object.entries(HELP_PLACES)) {
      const html = render(place);
      assert.deepEqual([...html.matchAll(/<summary>([^<]+)</g)].map((m) => m[1]), answers.map(({ q }) => q), place);
      assert.match(html, /<a class="hm-aid__btn" href="\/contact" role="button" aria-haspopup="dialog" aria-expanded="false" aria-label="Help">/);
      assert.match(html, /<dialog class="hm-aid__panel" aria-labelledby="help-panel-title">/, "closed until asked for");
      assert.match(html, /About <b>City Half<\/b>/);
      assert.match(html, new RegExp(`<input type="hidden" name="eventId" value="${EVENT}"/>`));
      assert.match(html, /<div class="hm-aid__body" hidden="">/, "the form waits behind the answers");
      assert.doesNotMatch(html, /name="event"|name="bib"|name="order"/);
      assert.ok(back.startsWith("Back to "));
    }
  });

  it("keeps the dropdowns after a send, sends once, and closes on Escape", () => {
    const source = read("src/components/HelpForm.tsx");
    // Without this React's reset after the action changes the chosen order (review of PR #244).
    assert.match(source, /onReset=\{\(resetEvent: FormEvent\) => resetEvent\.preventDefault\(\)\}/);
    assert.match(source, /onSubmit=\{[^\n]*if \(pending\) submitEvent\.preventDefault\(\);/);
    assert.match(source, /const sent = state\.status === "sent" && !again;/);
    assert.match(source, /<p className="hm-ask__fail" role="alert">/);
    assert.match(read("src/components/HelpPanel.tsx"), /if \(key\.key === "Escape" && !key\.defaultPrevented\) \{\n\s*key\.preventDefault\(\);\n\s*close\(\);/);
    assert.match(read("src/app/events/[eventId]/me/GalleryShopView.tsx"), /else root\.removeProperty\("--buy-bar-h"\);/);
    assert.match(read("src/app/contact/actions.ts"), /sendHelpMessage\(await participantApi\(\), form\)/);
  });

  it("asks which order only about a payment, with a way to say none of them", () => {
    const orders = [{ reference: "FS-1", label: "2 photos" }];
    assert.match(render("orders", orders), /name="order"[^>]*><option value="FS-1" selected="">2 photos<\/option><option value="">Not one of these<\/option>/);
    assert.doesNotMatch(render("gallery", orders), /name="order"/);
  });

  it("is on the sign-in, gallery and orders pages, clear of the buy bar and the cookie notice", () => {
    const event = read("src/app/events/[eventId]/page.tsx");
    assert.equal(event.match(/<HelpPanel place="sign-in"/g)?.length, 2);
    assert.match(event, /<HelpPanel place="gallery" [^>]*orders=\{helpOrders\(offer\?\.list\)\}/);
    assert.match(read("src/app/participant/orders/page.tsx"), /<HelpPanel place=\{orders && list \? "orders" : "sign-in"\}/);
    assert.match(read("src/app/events/[eventId]/me/GalleryShopView.tsx"), /setProperty\("--buy-bar-h"/);
    assert.match(read("src/app/help-panel.css"), /--aid-lift: calc\(var\(--cookie-notice-h, 0px\) \+ var\(--buy-bar-h, 0px\)\)/);
  });
});
