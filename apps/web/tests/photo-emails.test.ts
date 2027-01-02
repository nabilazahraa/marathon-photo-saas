import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { oneClickStop, stopPageFor, stopPhotoEmails } from "../src/lib/photo-email-stop.ts";
import {
  LOST,
  WAITING,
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
  type PhotoEmailCounts,
  type PhotoEmailState,
  type PhotoEmailStatus,
  type RunEnd,
} from "../src/lib/photo-emails.ts";

// P6-069: "Tell runners", one email to each runner whose photos are ready.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const EVENT = "13000000-0000-4000-8000-000000000001";
const TOKEN = `s1.${"A".repeat(43)}.${"b".repeat(43)}`;

const AS_OF = "2027-01-02T10:15:00.123456Z";
const COUNTS: PhotoEmailCounts = { asOf: AS_OF, withPhotos: 312, waiting: 312, sending: 0, failed: 0, unsure: 0, canRetry: 0, leftOut: 0 };
/** Counts beside the rest, as a test names them; the API gives none where nothing can go out. */
const status = ({ state = "ready", sent = 0, leftToday = state === "ready" ? 5000 : 0, ...counts }: Partial<PhotoEmailCounts> & { state?: PhotoEmailState; sent?: number; leftToday?: number } = {}): PhotoEmailStatus => ({
  state, sent, leftToday, lastSentAt: null, counts: state === "ready" || state === "daily_limit" ? { ...COUNTS, ...counts } : null,
});
/** `told` is what the API counts for the whole event. */
const batch = (told: number, given: Partial<PhotoEmailBatch> = {}): BatchResult =>
  ({ ok: true, batch: { sent: 40, failed: 0, unsure: 0, told, finished: false, stopped: null, ...given } });
const busy: BatchResult = { ok: false, why: "busy" };
const full: BatchResult = { ok: false, why: "full" };

/** Runs over the given answers, then fails the test if it asks for one more. */
async function runOver(answers: (BatchResult | Error)[], { stopAfter = Infinity, before = 0, count = 1000 } = {}) {
  const waits: number[] = [];
  const totals: string[] = [];
  let asked = 0;
  const result = await runBatches({
    before,
    count,
    send: async () => {
      const answer = answers[asked++];
      assert.ok(answer, "asked for more than the test gave");
      if (answer instanceof Error) throw answer;
      return answer;
    },
    wait: async (ms) => { waits.push(ms); },
    stopped: () => asked >= stopAfter,
    progress: ({ sent, failed, unsure, waiting }) => totals.push(`${sent}/${failed}/${unsure}${waiting ? ` ${waiting}` : ""}`),
  });
  return { result, waits, totals, asked };
}

describe("a run of batches", () => {
  it("asks until nobody is left, and counts what went wrong too", async () => {
    const { result, totals, waits } = await runOver([batch(140), batch(176, { sent: 36, failed: 2, unsure: 2 }), batch(181, { sent: 5, unsure: 1, finished: true })], { before: 100 });
    assert.deepEqual(result, { sent: 81, failed: 2, unsure: 3, end: "finished" });
    assert.deepEqual(totals, ["40/0/0", "76/2/2", "81/2/3"]);
    assert.deepEqual(waits, []);
  });

  it("stops where the API stops, and keeps what was told before", async () => {
    for (const stopped of ["off", "daily_limit", "not_open", "not_approved", "trouble"] as const) {
      const { result, asked } = await runOver([batch(40), batch(47, { sent: 7, failed: 3, stopped })]);
      assert.deepEqual(result, { sent: 47, failed: 3, unsure: 0, end: stopped });
      assert.equal(asked, 2);
    }
  });

  it("waits and asks again when there is no answer, says so, and not for ever", async () => {
    // The second batch went out and its answer got lost: the third one's count has it.
    const back = await runOver([batch(40), busy, new Error("offline"), batch(92, { sent: 12, finished: true })]);
    assert.deepEqual(back.result, { sent: 92, failed: 0, unsure: 0, end: "finished" });
    assert.deepEqual(back.totals, ["40/0/0", "40/0/0 busy", "40/0/0 busy", "92/0/0"]);
    assert.deepEqual(back.waits, [5_000, 5_000]);
    const gone = await runOver(Array<BatchResult>(6).fill(busy));
    assert.deepEqual(gone.result, { sent: 0, failed: 0, unsure: 0, end: "busy" });
    assert.equal(gone.waits.length, 5);
    // An answer in between starts the count again.
    const again = await runOver([...Array<BatchResult>(5).fill(busy), batch(40), ...Array<BatchResult>(5).fill(busy), batch(80, { finished: true })]);
    assert.equal(again.result.end, "finished");
  });

  it("counts what it sent itself, not what a colleague told at the same time", async () => {
    // A page that was open while a colleague told all 92.
    const old = await runOver([batch(92, { sent: 0, finished: true })], { count: 92 });
    assert.deepEqual(old.result, { sent: 0, failed: 0, unsure: 0, end: "finished" });
    assert.equal(describeRun(old.result).text, "Nobody was left to tell.");
    const both = await runOver([batch(72), batch(92, { sent: 12, finished: true })], { count: 92 });
    assert.equal(both.result.sent, 52);
    // An answer that got lost: the two can't be told apart, so it claims no more than was asked.
    const lost = await runOver([batch(40), busy, batch(250, { sent: 12, finished: true })], { count: 92 });
    assert.equal(lost.result.sent, 92);
    // The batch whose answer got lost was still sending when the next one answered.
    const going = await runOver([busy, batch(72), batch(92, { sent: 12, finished: true })], { count: 92 });
    assert.deepEqual([going.result.sent, going.totals], [92, ["0/0/0 busy", "72/0/0", "92/0/0"]]);
    // The first answer lost, while the emails of an earlier run were still going out.
    const first = await runOver([busy, batch(92, { sent: 2, finished: true })], { before: 80, count: 12 });
    assert.equal(first.result.sent, 12);
  });

  it("waits for its turn for about five minutes while others are sending", async () => {
    const turn = await runOver([...Array<BatchResult>(99).fill(full), batch(3, { sent: 3, finished: true })]);
    assert.deepEqual(turn.result, { sent: 3, failed: 0, unsure: 0, end: "finished" });
    assert.equal(turn.totals[0], "0/0/0 full");
    assert.equal(turn.waits.reduce((sum, ms) => sum + ms, 0), 297_000);
    assert.equal((await runOver(Array<BatchResult>(100).fill(full))).result.end, "full");
  });

  it("does not ask again once refused or signed out", async () => {
    for (const why of ["refused", "ended"] as const) {
      const { result, waits } = await runOver([batch(40), { ok: false, why }]);
      assert.deepEqual(result, { sent: 40, failed: 0, unsure: 0, end: why });
      assert.deepEqual(waits, []);
    }
  });

  it("ends when nothing moves although somebody is left", async () => {
    const still = batch(40, { sent: 0 });
    assert.equal((await runOver([batch(40), still, still, still])).result.end, "stuck");
    assert.equal((await runOver([still, still, batch(80), still, still, batch(120, { finished: true })])).result.end, "finished");
    // An email that was handed over is something, whatever became of it.
    const tried = [batch(0, { sent: 0, failed: 1 }), batch(0, { sent: 0, unsure: 1 })];
    assert.equal((await runOver([...tried, ...tried, batch(1, { sent: 1, finished: true })])).result.end, "finished");
  });

  it("finishes the emails that are going out when the person presses Stop", async () => {
    const { result, asked } = await runOver([batch(40), batch(80), batch(120)], { stopAfter: 2 });
    assert.deepEqual(result, { sent: 80, failed: 0, unsure: 0, end: "stopped" });
    assert.equal(asked, 2);
    // Pressed during the last ones: nobody is left, so nobody is said to be waiting.
    assert.equal((await runOver([batch(40, { finished: true })], { stopAfter: 1 })).result.end, "finished");
  });

  it("knows which API answers are worth asking again", () => {
    assert.deepEqual([401, 403, 404, 422, 429, 500, 503, 504, null].map(refusalFor),
      ["ended", "refused", "refused", "refused", "full", "busy", "busy", "busy", "busy"]);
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

  it("gives no figure that was not counted, and says what the panel is for", () => {
    for (const state of ["off", "not_open", "not_approved"] as const) {
      assert.equal(leadOf(status({ state })), null);
      assert.deepEqual(linesOf(status({ state }), 1204), ["Here you can email every runner whose photos are ready. Each gets one email."]);
      // Who was told is known without counting.
      assert.deepEqual(leadOf(status({ state, sent: 12 })), { figure: "12", text: "runners told" });
      assert.deepEqual(linesOf(status({ state, sent: 12 }), 1204), []);
    }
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
    const ask = askFirst(status({ waiting: 5000 }))!;
    assert.equal(ask.label, "Email 5,000 runners");
    assert.equal(ask.title, "Email 5,000 runners?");
    assert.deepEqual(ask.points, [
      "Emails can’t be taken back once they are sent.",
      "Each runner is told only once, even if more photos come later.",
      "It takes about 20 minutes. Keep this page open until it’s done.",
    ]);
    assert.deepEqual([ask.before, ask.count, ask.retryBefore], [0, 5000, null]);
    assert.equal(askFirst(status({ waiting: 1 }))!.label, "Email 1 runner");
    assert.match(askFirst(status())!.points[2]!, /about 2 minutes/);
    assert.match(askFirst(status({ waiting: 9 }))!.points[2]!, /about a minute/);
  });

  it("asks nothing where nothing can go out or nobody is left", () => {
    for (const given of [
      { state: "off" }, { state: "not_open" }, { state: "not_approved" }, { state: "daily_limit", waiting: 82, canRetry: 2 }, { waiting: 0 },
    ] satisfies Parameters<typeof status>[0][]) {
      assert.equal(askFirst(status(given)), null, given.state);
      assert.equal(askAgain(status(given)), null, given.state);
    }
  });

  it("asks about no more runners than today's emails allow", () => {
    const few = status({ waiting: 92, leftToday: 10 });
    const ask = askFirst(few)!;
    assert.deepEqual([ask.count, ask.label, ask.title], [10, "Email 10 runners", "Email 10 runners?"]);
    assert.equal(ask.points[2], "Only 10 more emails can go out today. The rest can be told tomorrow.");
    assert.match(ask.points[3]!, /about a minute/);
    assert.match(linesOf(few, 0).join(" "), /Only 10 more emails can go out today\. The rest can be told tomorrow\./);
    assert.match(linesOf(status({ waiting: 2, leftToday: 1 }), 0).join(" "), /Only 1 more email can go out today\./);
    const again = askAgain(status({ waiting: 0, failed: 12, canRetry: 12, leftToday: 5 }))!;
    assert.deepEqual([again.count, again.label, again.title], [5, "Try again (5)", "Email 5 runners again?"]);
    // Only for what the page showed: an email that goes wrong after it waits for another yes.
    assert.equal(again.retryBefore, AS_OF);
    // Said only where it holds somebody back.
    assert.doesNotMatch(linesOf(status({ waiting: 10, leftToday: 10 }), 0).join(" "), /today/);
    assert.doesNotMatch(linesOf(status({ state: "daily_limit" }), 0).join(" "), /today/);
  });

  it("counts on top of those whose emails are still going out, as after leaving the page", () => {
    const back = status({ sent: 45, sending: 35, waiting: 12, unsure: 3, canRetry: 3 });
    assert.deepEqual([askFirst(back)!.before, askFirst(back)!.count], [80, 12]);
    assert.deepEqual([askAgain(back)!.before, askAgain(back)!.count], [80, 3]);
  });

  it("warns of a second email only when an earlier one may have gone out", () => {
    assert.deepEqual(askAgain(status({ failed: 12, canRetry: 12 }))!.points, []);
    assert.equal(askAgain(status({ failed: 12, canRetry: 12 }))!.label, "Try again (12)");
    assert.match(askAgain(status({ unsure: 2, canRetry: 2 }))!.points.join(), /For 2 runners we can’t tell/);
  });

  it("explains every state that stops it, and every way a run ends", () => {
    assert.equal(blockedText(status(), false), null);
    for (const state of ["off", "daily_limit", "not_open", "not_approved"] as const) assert.ok(blockedText(status({ state }), false), state);
    assert.match(blockedText(status({ state: "off" }), false)!, /fotosho turns them on/);
    assert.doesNotMatch(blockedText(status({ state: "off" }), true)!, /fotosho turns them on/);
    // Nobody waits for tomorrow when nobody is left.
    assert.equal(blockedText(status({ state: "daily_limit", waiting: 0, sent: 312 }), false), null);
    const run = (end: RunEnd, sent = 0, failed = 0, unsure = 0) => describeRun({ sent, failed, unsure, end });
    assert.deepEqual(run("finished", 312), { text: "312 runners told.", error: false });
    assert.deepEqual(run("finished", 1, 1), { text: "1 runner told. 1 email could not be sent.", error: true });
    assert.deepEqual(run("finished"), { text: "Nobody was left to tell.", error: false });
    assert.deepEqual(run("stopped", 80), { text: "80 runners told. You stopped. The rest are still waiting.", error: false });
    // The same words as in the figures below it, where they are then not repeated.
    assert.deepEqual(run("finished", 2, 0, 1), { text: "2 runners told. For 1 runner we can’t tell if the email went out.", error: true });
    assert.ok(linesOf(status({ unsure: 1 }), 0).includes("For 1 runner we can’t tell if the email went out."));
    for (const end of ["stuck", "busy", "full", "refused", "ended", "off", "daily_limit", "not_open", "not_approved", "trouble"] satisfies RunEnd[]) {
      const { text, error } = run(end);
      assert.ok(text.length > 20 && error, end);
    }
    assert.match(run("busy", 80).text, /^80 runners told\. We couldn’t reach fotosho .* Reload the page to carry on; nobody is told twice\.$/);
    // How long it keeps trying depends on how the answers fail to come, so it promises no time.
    assert.equal(WAITING.busy, "fotosho isn’t answering. We’re trying again.");
    assert.match(WAITING.full, /Yours go out as soon as it’s your turn\./);
  });

  it("keeps what the run said where the page could not show its figures again", () => {
    // not_open: an event that is not published any more has no panel.
    assert.deepEqual([...LOST].sort(), ["busy", "ended", "not_open", "refused"]);
    const panel = read(`${DIR}/TellRunnersPanel.tsx`);
    assert.match(panel, /if \(LOST\.includes\(done\.end\)\) return show\(\);/);
    // Everywhere else the message and the new figures appear together.
    assert.match(panel, /refresh\(\(\) => \{\n\s+show\(\);\n\s+router\.refresh\(\);\n\s+\}\);/);
    assert.equal(panel.match(/router\.refresh\(\)/g)?.length, 1);
  });

  it("runs for as many as the question said, on top of those told before", () => {
    const panel = read(`${DIR}/TellRunnersPanel.tsx`);
    assert.match(panel, /async function start\(\{ before, count: total, retryBefore \}: Question\)/);
    assert.match(panel, /runBatches\(\{\n\s+before,\n\s+count: total,\n/);
    assert.match(panel, /send: \(\) => send\(eventId, before \+ total, retryBefore\),/);
    assert.doesNotMatch(panel, /status\.sent/);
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
    const given = ${JSON.stringify({
      ready: status(),
      off: status({ state: "off" }),
      toldAndOff: status({ state: "off", sent: 312 }),
      told: status({ waiting: 0, sent: 312, failed: 2, canRetry: 2 }),
      nobody: status({ waiting: 0, withPhotos: 0 }),
      usedUp: status({ state: "daily_limit", waiting: 82, sent: 10 }),
      few: status({ waiting: 92, leftToday: 10 }),
    })};
    const panel = (status, props = {}) => renderToStaticMarkup(createElement(TellRunnersPanel, {
      eventId: "${EVENT}", status, lastSent: null, processing: 0, platformAdmin: false, send: async () => ({ ok: false, why: "busy" }), ...props }));
    for (const [name, status] of Object.entries(given)) out[name] = panel(status);
    out.offAdmin = panel(given.off, { platformAdmin: true });
    out.told = panel(given.told, { lastSent: "2 Jan 2027, 10:15" });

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
    const answer = { sent: 40, failed: 0, unsure: 0, told: 40, finished: false, stopped: null };
    await act("sent", ["${EVENT}", 312, null], session, json(200, answer));
    await act("retry", ["${EVENT}", 2, "${AS_OF}"], session, json(200, answer));
    await act("badId", ["../admin", 312, null], session, json(200, answer));
    await act("signedOut", ["${EVENT}", 312, null], null, json(200, answer));
    await act("expired", ["${EVENT}", 312, null], session, json(401, {}));
    await act("forbidden", ["${EVENT}", 312, null], session, json(403, {}));
    await act("noNumber", ["${EVENT}"], session, json(422, {}));
    await act("full", ["${EVENT}", 312, null], session, json(429, {}));
    await act("down", ["${EVENT}", 312, null], session, json(503, {}));
    await act("offline", ["${EVENT}", 312, null], session, () => { throw new Error("offline"); });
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
    for (const markup of [html.off!, html.offAdmin!, html.toldAndOff!, html.nobody!]) assert.doesNotMatch(markup, /<button|<form/);
    assert.equal(text(html.off!).trim(), "Here you can email every runner whose photos are ready. Each gets one email. These emails are switched off for now. fotosho turns them on.");
    assert.match(text(html.toldAndOff!), /^ 312 runners told These emails are switched off for now\./);
    assert.doesNotMatch(html.off!, /dashboard\/admin/);
    assert.match(html.offAdmin!, /href="\/dashboard\/admin#hm-ad-mail"/);
    // The admin page has a loading screen, so it goes to that panel itself.
    assert.match(read("src/app/dashboard/admin/page.tsx"), /id="hm-ad-mail" aria-labelledby="hm-ad-mail-t">\n\s+<LandHere id="hm-ad-mail" \/>/);
  });

  it("shows who was told and offers the failed ones again", () => {
    assert.match(text(html.told!), /312 runners told .* 2 emails could not be sent\. Last email 2 Jan 2027, 10:15\./);
    assert.match(html.told!, /Try again \(2\)<\/button>/);
    assert.doesNotMatch(html.told!, /Email \d+ runners?<\/button>/);
    assert.match(text(html.usedUp!), /Today’s emails are used up\. The rest can be told tomorrow\./);
    assert.doesNotMatch(html.usedUp!, /<button/);
    assert.match(html.few!, /Email 10 runners<\/button><dialog/);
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
    assert.deepEqual(actions.sent, { got: { ok: true, batch: { sent: 40, failed: 0, unsure: 0, told: 40, finished: false, stopped: null } }, calls: [[url, "POST", "Bearer synthetic", '{"upTo":312,"retryBefore":null}']] });
    assert.deepEqual(actions.retry!.calls, [[url, "POST", "Bearer synthetic", `{"upTo":2,"retryBefore":"${AS_OF}"}`]]);
    for (const [name, why, calls] of [["badId", "refused", 0], ["signedOut", "ended", 0], ["expired", "ended", 1], ["forbidden", "refused", 1], ["noNumber", "refused", 1], ["full", "full", 1], ["down", "busy", 1], ["offline", "busy", 1]] as const) {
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
