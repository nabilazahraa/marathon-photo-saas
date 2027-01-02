import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { oneClickStop, stopPageFor, stopPhotoEmails } from "../src/lib/photo-email-stop.ts";
import {
  askAgain,
  askFirst,
  blockedText,
  describeRun,
  leadOf,
  linesOf,
  refusalFor,
  runBatches,
  stopTokenFrom,
  type BatchResult,
  type PhotoEmailBatch,
  type PhotoEmailState,
  type PhotoEmailStatus,
  type RunEnd,
} from "../src/lib/photo-emails.ts";

// P6-069: "Tell runners", one email to each runner whose photos are ready.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const EVENT = "13000000-0000-4000-8000-000000000001";
const TOKEN = `s1.local.${"A".repeat(43)}.${"b".repeat(43)}`;

const status = (given: Partial<PhotoEmailStatus> = {}): PhotoEmailStatus => ({
  state: "ready", runners: 400, withPhotos: 312, waiting: 312, sending: 0, sent: 0, failed: 0, unsure: 0,
  canRetry: 0, leftOut: 0, lastSentAt: null, ...given,
});
const batch = (given: Partial<PhotoEmailBatch> = {}): BatchResult =>
  ({ ok: true, batch: { sent: 40, failed: 0, finished: false, stopped: null, ...given } });
const busy: BatchResult = { ok: false, why: "busy" };

/** Runs over the given answers, then fails the test if it asks for one more. */
async function runOver(answers: (BatchResult | Error)[], stopAfter = Infinity) {
  const waits: number[] = [];
  const totals: string[] = [];
  let asked = 0;
  const result = await runBatches({
    send: async () => {
      const answer = answers[asked++];
      assert.ok(answer, "asked for more than the test gave");
      if (answer instanceof Error) throw answer;
      return answer;
    },
    wait: async (ms) => { waits.push(ms); },
    stopped: () => asked >= stopAfter,
    progress: ({ sent, failed }) => totals.push(`${sent}/${failed}`),
  });
  return { result, waits, totals, asked };
}

describe("a run of batches", () => {
  it("asks until nobody is left and adds up what the API answered", async () => {
    const { result, totals, waits } = await runOver([batch(), batch({ sent: 38, failed: 2 }), batch({ sent: 5, finished: true })]);
    assert.deepEqual(result, { sent: 83, failed: 2, end: "finished" });
    assert.deepEqual(totals, ["40/0", "78/2", "83/2"]);
    assert.deepEqual(waits, []);
  });

  it("stops where the API stops, and keeps what was told before", async () => {
    for (const stopped of ["off", "daily_limit", "not_open", "not_approved", "trouble"] as const) {
      const { result, asked } = await runOver([batch(), batch({ sent: 7, failed: 3, stopped })]);
      assert.deepEqual(result, { sent: 47, failed: 3, end: stopped });
      assert.equal(asked, 2);
    }
  });

  it("waits and asks again when there is no answer, but not for ever", async () => {
    const back = await runOver([batch(), busy, new Error("offline"), batch({ finished: true })]);
    assert.deepEqual(back.result, { sent: 80, failed: 0, end: "finished" });
    assert.deepEqual(back.waits, [5_000, 5_000]);
    const gone = await runOver(Array<BatchResult>(6).fill(busy));
    assert.deepEqual(gone.result, { sent: 0, failed: 0, end: "busy" });
    assert.equal(gone.waits.length, 5);
    // An answer in between starts the count again.
    const again = await runOver([...Array<BatchResult>(5).fill(busy), batch(), ...Array<BatchResult>(5).fill(busy), batch({ finished: true })]);
    assert.equal(again.result.end, "finished");
  });

  it("does not ask again once refused or signed out", async () => {
    for (const why of ["refused", "ended"] as const) {
      const { result, waits } = await runOver([batch(), { ok: false, why }]);
      assert.deepEqual(result, { sent: 40, failed: 0, end: why });
      assert.deepEqual(waits, []);
    }
  });

  it("ends when nothing moves although somebody is left", async () => {
    const still = batch({ sent: 0 });
    assert.equal((await runOver([batch(), still, still, still])).result.end, "stuck");
    assert.equal((await runOver([still, still, batch(), still, still, batch({ finished: true })])).result.end, "finished");
  });

  it("finishes the emails that are going out when the person presses Stop", async () => {
    const { result, asked } = await runOver([batch(), batch(), batch()], 2);
    assert.deepEqual(result, { sent: 80, failed: 0, end: "stopped" });
    assert.equal(asked, 2);
  });

  it("knows which API answers are worth asking again", () => {
    assert.deepEqual([401, 403, 404, 422, 429, 500, 503, 504, null].map(refusalFor),
      ["ended", "refused", "refused", "refused", "busy", "busy", "busy", "busy", "busy"]);
  });
});

describe("what the panel says", () => {
  it("leads with who is waiting, then who was told", () => {
    assert.deepEqual(leadOf(status()), { figure: "312", text: "runners have photos and haven’t been told" });
    assert.deepEqual(leadOf(status({ waiting: 1 })), { figure: "1", text: "runner has photos and hasn’t been told" });
    assert.deepEqual(leadOf(status({ waiting: 0, sent: 1240 })), { figure: "1,240", text: "runners told" });
    assert.deepEqual(leadOf(status({ waiting: 0, withPhotos: 0 })), { figure: "Nobody yet", text: "has photos to see" });
    assert.deepEqual(leadOf(status({ waiting: 0, withPhotos: 3, failed: 3 })), { figure: "Nobody yet", text: "has been told" });
  });

  it("says what went wrong, and who is left out and why", () => {
    const lines = linesOf(status({ waiting: 0, sent: 300, sending: 1, failed: 2, unsure: 3, canRetry: 5, leftOut: 1 }), 0).join(" ");
    assert.match(lines, /1 email is going out now\./);
    assert.match(lines, /2 emails could not be sent\./);
    assert.match(lines, /For 3 runners we can’t tell if the email went out\./);
    assert.match(lines, /1 runner can’t be emailed: they asked for no more of these emails, or two runners share one address\./);
    assert.match(linesOf(status({ failed: 1 }), 0).join(" "), /1 email could not be sent, after three tries\./);
  });

  it("suggests waiting while photos are still being processed, and only then", () => {
    assert.match(linesOf(status(), 1204).join(" "), /1,204 photos are still being processed\. A runner is told only once, so you may want to wait\./);
    assert.doesNotMatch(linesOf(status(), 0).join(" "), /processed/);
    assert.doesNotMatch(linesOf(status({ waiting: 0, sent: 5 }), 9).join(" "), /processed/);
  });

  it("asks before sending, with the number, that it happens once, and the time it takes", () => {
    const ask = askFirst(status({ waiting: 5000 }));
    assert.equal(ask.label, "Email 5,000 runners");
    assert.equal(ask.title, "Email 5,000 runners?");
    assert.deepEqual(ask.points, [
      "Emails can’t be taken back once they are sent.",
      "Each runner is told only once, even if more photos come later.",
      "It takes about 20 minutes. Keep this page open until it’s done.",
    ]);
    assert.equal(askFirst(status({ waiting: 1 })).label, "Email 1 runner");
    assert.match(askFirst(status()).points[2]!, /about 2 minutes/);
    assert.match(askFirst(status({ waiting: 9 })).points[2]!, /about a minute/);
  });

  it("warns of a second email only when an earlier one may have gone out", () => {
    assert.deepEqual(askAgain(status({ failed: 12, canRetry: 12 })).points, []);
    assert.equal(askAgain(status({ failed: 12, canRetry: 12 })).label, "Try again (12)");
    assert.match(askAgain(status({ unsure: 2, canRetry: 2 })).points.join(), /For 2 runners we can’t tell/);
  });

  it("explains every state that stops it, and every way a run ends", () => {
    assert.equal(blockedText("ready", false), null);
    for (const state of ["off", "daily_limit", "not_open", "not_approved"] satisfies PhotoEmailState[]) assert.ok(blockedText(state, false), state);
    assert.match(blockedText("off", false)!, /fotosho turns them on/);
    assert.doesNotMatch(blockedText("off", true)!, /fotosho turns them on/);
    assert.deepEqual(describeRun({ sent: 312, failed: 0, end: "finished" }), { text: "312 runners told.", error: false });
    assert.deepEqual(describeRun({ sent: 1, failed: 1, end: "finished" }), { text: "1 runner told. 1 email could not be sent.", error: true });
    assert.deepEqual(describeRun({ sent: 0, failed: 0, end: "finished" }), { text: "Nobody was left to tell.", error: false });
    assert.deepEqual(describeRun({ sent: 80, failed: 0, end: "stopped" }), { text: "80 runners told. You stopped. The rest are still waiting.", error: false });
    for (const end of ["stuck", "busy", "refused", "ended", "off", "daily_limit", "not_open", "not_approved", "trouble"] satisfies RunEnd[]) {
      const { text, error } = describeRun({ sent: 0, failed: 0, end });
      assert.ok(text.length > 20 && error, end);
    }
  });
});

describe("the link that stops these emails", () => {
  const calls: { url: string; origin: string | null; cookie: string | null; body: string }[] = [];
  const api = (answer: number | Error) => ({
    baseUrl: "https://api.example.invalid", webOrigin: "https://fotosho.example.invalid",
    fetchImpl: async (url: string, init: RequestInit) => {
      const headers = new Headers(init.headers);
      calls.push({ url, origin: headers.get("origin"), cookie: headers.get("cookie"), body: String(init.body) });
      if (answer instanceof Error) throw answer;
      return new Response(null, { status: answer });
    },
  });

  it("hands a token of the right shape to the API, as this site", async () => {
    assert.equal(await stopPhotoEmails(api(204), TOKEN), "stopped");
    assert.deepEqual(calls.splice(0), [{ url: "https://api.example.invalid/v1/photo-emails/stop", origin: "https://fotosho.example.invalid", cookie: null, body: JSON.stringify({ token: TOKEN }) }]);
    for (const value of [undefined, null, "", ["a", "b"], "a b", "a/../b", "x".repeat(301), "é"]) {
      assert.equal(stopTokenFrom(value), null);
      assert.equal(await stopPhotoEmails(api(204), value), "bad_link");
    }
    assert.deepEqual(calls, []);
  });

  it("tells a wrong link from a service that did not answer", async () => {
    assert.equal(await stopPhotoEmails(api(404), TOKEN), "bad_link");
    assert.equal(await stopPhotoEmails(api(422), TOKEN), "bad_link");
    for (const answer of [500, 503, 403, new Error("offline")]) assert.equal(await stopPhotoEmails(api(answer), TOKEN), "unavailable");
    assert.equal(await stopPhotoEmails(null, TOKEN), "unavailable");
    calls.length = 0;
  });

  it("answers the mail app's own button, which sends no origin and no cookies", async () => {
    const press = (query: string) => new Request(`https://fotosho.example.invalid/api/email-stop${query}`, { method: "POST", body: "List-Unsubscribe=One-Click" });
    const answer = await oneClickStop(press(`?t=${TOKEN}`), api(204));
    assert.deepEqual([answer.status, await answer.text(), answer.headers.get("cache-control")], [200, "", "no-store"]);
    assert.equal(calls.splice(0).length, 1);
    assert.equal((await oneClickStop(press(""), api(204))).status, 404);
    assert.equal((await oneClickStop(press(`?t=${TOKEN}`), api(404))).status, 404);
    // The provider tries again later.
    assert.equal((await oneClickStop(press(`?t=${TOKEN}`), api(503))).status, 503);
    calls.length = 0;
  });

  it("changes nothing when that address is only opened", () => {
    const open = (query: string) => stopPageFor(new Request(`https://fotosho.example.invalid/api/email-stop${query}`));
    assert.deepEqual([open(`?t=${TOKEN}`).status, open(`?t=${TOKEN}`).headers.get("location")], [307, `/emails/stop?t=${TOKEN}`]);
    assert.equal(open("?t=https://evil.example.invalid/").headers.get("location"), "/emails/stop");
    assert.equal(open("").headers.get("location"), "/emails/stop");
    assert.deepEqual(calls, []);
  });
});

/** Renders the real panel and page, and runs the real action, with the session and API replaced. */
function real(): Record<string, string> & { actions: Record<string, { got: unknown; calls: unknown[] }> } {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createRequire, registerHooks } from "node:module";
    import { pathToFileURL } from "node:url";
    const reactUrl = pathToFileURL(createRequire(pathToFileURL(process.cwd() + "/").href).resolve("react")).href;
    const stubs = {
      "stub:css": "export default {};",
      "stub:link": 'import { createElement } from "' + reactUrl + '"; export default function Link({ prefetch, ...props }) { return createElement("a", props); }',
      "stub:navigation": 'export const useRouter = () => ({ refresh() {} }); export const redirect = (to) => { throw new Error("REDIRECT " + to); }; export const unstable_rethrow = () => {}; export const notFound = () => { throw new Error("NOT_FOUND"); };',
      "stub:cache": "export const refresh = () => {};",
      "stub:session": "export const currentSession = async () => globalThis.session;",
      "stub:only": "",
      "stub:participant": "export const participantApi = async () => globalThis.participantApi ?? null;",
    };
    const names = { "next/link": "stub:link", "next/navigation": "stub:navigation", "next/cache": "stub:cache", "server-only": "stub:only" };
    registerHooks({
      resolve(specifier, context, next) {
        if (names[specifier]) return { url: names[specifier], shortCircuit: true };
        if (specifier.endsWith(".css")) return { url: "stub:css", shortCircuit: true };
        if (specifier.endsWith("/server/session.ts") || specifier === "./session.ts") return { url: "stub:session", shortCircuit: true };
        if (specifier.endsWith("/server/participant.ts")) return { url: "stub:participant", shortCircuit: true };
        return next(specifier, context);
      },
      load(url, context, next) {
        return url in stubs ? { format: "module", source: stubs[url], shortCircuit: true } : next(url, context);
      },
    });
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const open = (file) => import(pathToFileURL(file).href);
    const out = {};
    const { TellRunnersPanel } = await open(${JSON.stringify(`${DIR}/TellRunnersPanel.tsx`)});
    const base = ${JSON.stringify(status())};
    const panel = (given, props = {}) => renderToStaticMarkup(createElement(TellRunnersPanel, {
      eventId: "${EVENT}", status: { ...base, ...given }, lastSent: null, processing: 0, platformAdmin: false, send: async () => ({ ok: false, why: "busy" }), ...props }));
    out.ready = panel({});
    out.off = panel({ state: "off" });
    out.offAdmin = panel({ state: "off" }, { platformAdmin: true });
    out.told = panel({ waiting: 0, sent: 312, failed: 2, canRetry: 2 }, { lastSent: "2 Jan 2027, 10:15" });
    out.nobody = panel({ waiting: 0, withPhotos: 0 });

    const { default: StopPage } = await open("src/app/emails/stop/page.tsx");
    const page = async (query) => renderToStaticMarkup(await StopPage({ searchParams: Promise.resolve(query) }));
    out.stop = await page({ t: "${TOKEN}" });
    out.stopAgain = await page({ t: "${TOKEN}", again: "1" });
    out.stopDone = await page({ done: "1" });
    out.stopBad = await page({ t: "not a token <b>" });

    process.env.MARATHON_API_BASE_URL = "https://api.example.invalid";
    const { sendPhotoEmails } = await open(${JSON.stringify(`${DIR}/actions.ts`)});
    out.actions = {};
    const act = async (name, args, session, answer) => {
      const calls = [];
      globalThis.session = session;
      globalThis.fetch = async (url, init) => { calls.push([url, init.method, new Headers(init.headers).get("authorization"), init.body]); return answer(); };
      out.actions[name] = { got: await sendPhotoEmails(...args), calls };
    };
    const session = { id: "s", session: { accessToken: "synthetic" } };
    const json = (code, body) => () => new Response(JSON.stringify(body), { status: code });
    const answer = { sent: 40, failed: 0, finished: false, stopped: null };
    await act("sent", ["${EVENT}", false], session, json(200, answer));
    await act("retry", ["${EVENT}", true], session, json(200, answer));
    await act("notTrue", ["${EVENT}", "yes"], session, json(200, answer));
    await act("badId", ["../admin", false], session, json(200, answer));
    await act("signedOut", ["${EVENT}", false], null, json(200, answer));
    await act("expired", ["${EVENT}", false], session, json(401, {}));
    await act("forbidden", ["${EVENT}", false], session, json(403, {}));
    await act("full", ["${EVENT}", false], session, json(503, {}));
    await act("offline", ["${EVENT}", false], session, () => { throw new Error("offline"); });
    process.stdout.write(JSON.stringify(out));
  `], { cwd: WEB, encoding: "utf8", timeout: 60_000 });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

describe("the real panel, page and action", () => {
  const html = real();
  const text = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

  it("offers the emails behind a question, and nothing while they are off", () => {
    assert.match(html.ready!, /Email 312 runners<\/button><dialog/);
    assert.match(html.ready!, /Send emails<\/button>/);
    // Disabled until the script is ready: an early press must not skip the question.
    assert.equal(html.ready!.match(/type="submit" disabled=""/g)?.length, 2);
    for (const markup of [html.off!, html.offAdmin!, html.nobody!]) assert.doesNotMatch(markup, /<button|<form/);
    assert.match(text(html.off!), /These emails are switched off for now\. fotosho turns them on\./);
    assert.doesNotMatch(html.off!, /dashboard\/admin/);
    assert.match(html.offAdmin!, /href="\/dashboard\/admin#hm-ad-mail"/);
    assert.match(read("src/app/dashboard/admin/page.tsx"), /id="hm-ad-mail"/);
  });

  it("shows who was told and offers the failed ones again", () => {
    assert.match(text(html.told!), /312 runners told .* 2 emails could not be sent\. Last email 2 Jan 2027, 10:15\./);
    assert.match(html.told!, /Try again \(2\)<\/button>/);
    assert.doesNotMatch(html.told!, /Email \d+ runners?<\/button>/);
    assert.match(text(html.nobody!), /Nobody yet has photos to see Once photos are published and matched to runners, you can email those runners here\./);
  });

  it("is on the event's Overview for owners and admins, once a published event has photos", () => {
    const page = read(`${DIR}/page.tsx`);
    assert.match(page, /\{can\.manage && event\.status === "published" && !noPhotos \? \(\s*<Suspense fallback=\{<TellRunnersLoading \/>\}>/);
    assert.match(read(`${DIR}/TellRunners.tsx`), /client\.get<PhotoEmailStatus>\(`\/v1\/organizer\/events\/\$\{event\.id\}\/photo-emails`\)/);
  });

  it("asks the API for one batch as the signed-in person, and answers instead of redirecting", () => {
    const { actions } = html;
    const url = `https://api.example.invalid/v1/organizer/events/${EVENT}/photo-emails/batches`;
    assert.deepEqual(actions.sent, { got: { ok: true, batch: { sent: 40, failed: 0, finished: false, stopped: null } }, calls: [[url, "POST", "Bearer synthetic", '{"retry":false}']] });
    assert.deepEqual(actions.retry!.calls, [[url, "POST", "Bearer synthetic", '{"retry":true}']]);
    assert.deepEqual(actions.notTrue!.calls, [[url, "POST", "Bearer synthetic", '{"retry":false}']]);
    for (const [name, why, calls] of [["badId", "refused", 0], ["signedOut", "ended", 0], ["expired", "ended", 1], ["forbidden", "refused", 1], ["full", "busy", 1], ["offline", "busy", 1]] as const) {
      assert.deepEqual(actions[name]!.got, { ok: false, why }, name);
      assert.equal(actions[name]!.calls.length, calls, name);
    }
  });

  it("stops emails with a button, never by opening the page, and repeats nothing from the address", () => {
    assert.match(html.stop!, /<h1 id="stop-title" class="hm-err__h">Stop photo emails\?<\/h1>/);
    assert.match(html.stop!, new RegExp(`<input type="hidden" name="token" value="${TOKEN.replaceAll(".", "\\.")}"/>`));
    assert.match(html.stop!, /<button type="submit" class="hm-btn hm-btn--primary">Stop these emails<\/button>/);
    assert.doesNotMatch(html.stop!, /role="alert"/);
    assert.match(html.stopAgain!, /role="alert"><strong>That didn’t work, so nothing has changed yet\./);
    assert.match(text(html.stopDone!), /You won’t get these emails again/);
    assert.match(text(html.stopBad!), /This link doesn’t work/);
    for (const markup of [html.stopDone!, html.stopBad!]) assert.doesNotMatch(markup, /<form|not a token/);
    assert.match(read("src/app/emails/stop/page.tsx"), /robots: \{ index: false, follow: false \}/);
    assert.doesNotMatch(read("src/app/emails/stop/page.tsx"), /stopPhotoEmails|participantApi/);
  });
});
