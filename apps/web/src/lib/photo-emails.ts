/**
 * P6-069: "Tell runners", one email to each runner whose photos are ready. Pure, so it is tested
 * without a browser. The API decides who is told and sends at most 40 emails for one request; the
 * page asks for the next ones until nobody is left. Leaving the page is safe: whoever was not
 * reached still waits, and the API never tells a runner twice.
 */

export type PhotoEmailState = "ready" | "off" | "daily_limit" | "not_open" | "not_approved";

/** What the API says about one event: counts only, never who. */
export interface PhotoEmailStatus {
  state: PhotoEmailState;
  runners: number;
  withPhotos: number;
  /** Have a photo they can see and were not told yet. */
  waiting: number;
  sending: number;
  sent: number;
  failed: number;
  /** Handed to a send that never said how it ended. */
  unsure: number;
  /** How many of `failed` and `unsure` may be tried again. */
  canRetry: number;
  /** Asked for no more of these emails, or two runners share the address. */
  leftOut: number;
  lastSentAt: string | null;
}

export interface PhotoEmailBatch {
  sent: number;
  failed: number;
  finished: boolean;
  stopped: "off" | "daily_limit" | "not_open" | "not_approved" | "trouble" | null;
}

/** The platform's daily limit for all organizers together; 0 is off. */
export interface PhotoEmailSettings {
  dailyLimit: number;
  usedToday: number;
}
export const PHOTO_EMAIL_LIMIT_MAX = 20_000;

/** `busy`: no answer, or the API is full. It may have sent some of these emails; asking again is
 * safe. `refused`: not allowed any more. `ended`: signed out. */
export type BatchRefusal = "busy" | "refused" | "ended";
export type BatchResult = { ok: true; batch: PhotoEmailBatch } | { ok: false; why: BatchRefusal };

export function refusalFor(status: number | null): BatchRefusal {
  if (status === 401) return "ended";
  return status === null || status === 429 || status >= 500 ? "busy" : "refused";
}

export type RunEnd = "finished" | "stopped" | "stuck" | BatchRefusal | NonNullable<PhotoEmailBatch["stopped"]>;
export interface RunTotals { sent: number; failed: number }
export interface RunResult extends RunTotals { end: RunEnd }

const BUSY_WAIT_MS = 5_000;
const BUSY_TRIES = 6;
/** Answers in a row in which nothing was sent and yet somebody is left. */
const IDLE_ANSWERS = 3;

export async function runBatches({ send, wait, stopped, progress }: {
  send: () => Promise<BatchResult>;
  wait: (ms: number) => Promise<void>;
  stopped: () => boolean;
  progress: (totals: RunTotals) => void;
}): Promise<RunResult> {
  let sent = 0;
  let failed = 0;
  let busy = 0;
  let idle = 0;
  while (!stopped()) {
    const got = await send().catch((): BatchResult => ({ ok: false, why: "busy" }));
    if (!got.ok) {
      busy += 1;
      if (got.why !== "busy" || busy >= BUSY_TRIES) return { sent, failed, end: got.why };
      await wait(BUSY_WAIT_MS);
      continue;
    }
    busy = 0;
    sent += got.batch.sent;
    failed += got.batch.failed;
    progress({ sent, failed });
    if (got.batch.stopped) return { sent, failed, end: got.batch.stopped };
    if (got.batch.finished) return { sent, failed, end: "finished" };
    idle = got.batch.sent + got.batch.failed > 0 ? 0 : idle + 1;
    if (idle >= IDLE_ANSWERS) return { sent, failed, end: "stuck" };
  }
  return { sent, failed, end: "stopped" };
}

// What the panel says -----------------------------------------------------------------------

const n = (value: number) => Math.max(0, value).toLocaleString("en-GB");
const runners = (count: number) => (count === 1 ? "1 runner" : `${n(count)} runners`);
const emails = (count: number) => (count === 1 ? "1 email" : `${n(count)} emails`);

/** About 250 emails a minute, with the time between two requests. */
const minutes = (count: number) => {
  const about = Math.max(1, Math.ceil(count / 250));
  return about === 1 ? "about a minute" : `about ${n(about)} minutes`;
};

/** The one figure of the panel. */
export function leadOf(status: PhotoEmailStatus): { figure: string; text: string } {
  if (status.waiting > 0) {
    return { figure: n(status.waiting), text: status.waiting === 1 ? "runner has photos and hasn’t been told" : "runners have photos and haven’t been told" };
  }
  if (status.sent > 0) return { figure: n(status.sent), text: status.sent === 1 ? "runner told" : "runners told" };
  return { figure: "Nobody yet", text: status.withPhotos > 0 ? "has been told" : "has photos to see" };
}

/** What to know under the figure, one sentence each. */
export function linesOf(status: PhotoEmailStatus, processing: number): string[] {
  const lines: string[] = [];
  if (status.waiting > 0) {
    lines.push("Each gets one email that says how many photos we found, with a link to this event’s gallery.");
    if (processing > 0) lines.push(`${n(processing)} ${processing === 1 ? "photo is" : "photos are"} still being processed. A runner is told only once, so you may want to wait.`);
  } else if (status.sent > 0) {
    lines.push("Runners whose first photos come later can be told then.");
  } else if (status.withPhotos === 0) {
    lines.push("Once photos are published and matched to runners, you can email those runners here.");
  }
  if (status.sending > 0) lines.push(`${emails(status.sending)} ${status.sending === 1 ? "is" : "are"} going out now.`);
  if (status.failed > 0) lines.push(`${emails(status.failed)} could not be sent${status.canRetry === 0 ? ", after three tries" : ""}.`);
  if (status.unsure > 0) lines.push(`For ${runners(status.unsure)} we can’t tell if the email went out.`);
  if (status.leftOut > 0) lines.push(`${runners(status.leftOut)} can’t be emailed: they asked for no more of these emails, or two runners share one address.`);
  return lines;
}

/** Why nothing can be sent now, or null. */
export function blockedText(state: PhotoEmailState, platformAdmin: boolean): string | null {
  switch (state) {
    case "ready":
      return null;
    case "off":
      return platformAdmin ? "These emails are switched off." : "These emails are switched off for now. fotosho turns them on.";
    case "daily_limit":
      return "Today’s emails are used up. The rest can be told tomorrow.";
    case "not_open":
      return "Runners can’t open this event’s gallery now, so they can’t be told.";
    case "not_approved":
      return "You can tell runners once fotosho has approved this event.";
  }
}

export interface Question { label: string; title: string; body: string; points: string[] }

/** The box before the first emails. */
export function askFirst(status: PhotoEmailStatus): Question {
  return {
    label: `Email ${runners(status.waiting)}`,
    title: `Email ${runners(status.waiting)}?`,
    body: "Each gets one email that says how many photos we found, with a link to this event’s gallery.",
    points: [
      "Emails can’t be taken back once they are sent.",
      "Each runner is told only once, even if more photos come later.",
      `It takes ${minutes(status.waiting)}. Keep this page open until it’s done.`,
    ],
  };
}

/** The box before trying again. */
export function askAgain(status: PhotoEmailStatus): Question {
  return {
    label: `Try again (${n(status.canRetry)})`,
    title: `Email ${runners(status.canRetry)} again?`,
    body: "We’ll try the emails that didn’t go out.",
    points: status.unsure > 0 ? [`For ${runners(status.unsure)} we can’t tell if the first email went out, so some may get a second one.`] : [],
  };
}

const REASON: Record<Exclude<RunEnd, "finished">, string> = {
  stopped: "You stopped. The rest are still waiting.",
  daily_limit: "Today’s emails are used up. The rest can be told tomorrow.",
  trouble: "Several emails in a row could not be sent, so we stopped. Try again later.",
  off: "These emails were switched off, so we stopped.",
  not_open: "Runners can’t open this event’s gallery any more, so we stopped.",
  not_approved: "This event isn’t approved any more, so we stopped.",
  stuck: "Someone else may be sending these emails too. Reload the page to see how many are left.",
  busy: "We couldn’t reach fotosho for a while. Press the button again in a few minutes; nobody is told twice.",
  refused: "You can’t send these emails any more. Reload the page to see why.",
  ended: "Your sign-in has ended. Sign in again to carry on; nobody is told twice.",
};

/** What a run did, in plain words. */
export function describeRun({ sent, failed, end }: RunResult): { text: string; error: boolean } {
  const said: string[] = [];
  if (sent > 0) said.push(`${runners(sent)} told.`);
  if (failed > 0) said.push(`${emails(failed)} could not be sent.`);
  if (end === "finished" && said.length === 0) said.push("Nobody was left to tell.");
  if (end !== "finished") said.push(REASON[end]);
  return { text: said.join(" "), error: failed > 0 || !["finished", "stopped"].includes(end) };
}

// The link that stops these emails ------------------------------------------------------------

/** The token's shape, as the API accepts it. Anything else is not a link of ours. */
export function stopTokenFrom(value: unknown): string | null {
  return typeof value === "string" && /^[A-Za-z0-9._-]{1,300}$/.test(value) ? value : null;
}
