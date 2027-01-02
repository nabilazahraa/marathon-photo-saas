/**
 * P6-069: "Tell runners", one email to each runner whose photos are ready. Pure, so it is tested
 * without a browser. The API decides who is told and sends at most 40 emails for one request; the
 * page asks for the next ones until nobody is left, or until as many were told as the question
 * said. Leaving the page is safe: whoever was not reached still waits, and the API never tells a
 * runner twice.
 */

export type PhotoEmailState = "ready" | "off" | "daily_limit" | "not_open" | "not_approved";

/** Of an event's runners with photos they can see. */
export interface PhotoEmailCounts {
  /** When they were counted. */
  asOf: string;
  withPhotos: number;
  /** Were not told yet. */
  waiting: number;
  sending: number;
  failed: number;
  /** An email was on its way and nobody knows if it went out. */
  unsure: number;
  /** How many of `failed` and `unsure` may be tried again. */
  canRetry: number;
  /** Asked for no more of these emails, or two runners share the address. */
  leftOut: number;
}

/** What the API says about one event: counts only, never who. */
export interface PhotoEmailStatus {
  state: PhotoEmailState;
  sent: number;
  lastSentAt: string | null;
  /** How many of `waiting` and `canRetry` today's emails still allow. */
  leftToday: number;
  /** Null where no email can go out today or tomorrow: nobody is counted then. */
  counts: PhotoEmailCounts | null;
}

export interface PhotoEmailBatch {
  sent: number;
  failed: number;
  unsure: number;
  /** All runners of the event told so far. */
  told: number;
  finished: boolean;
  stopped: "off" | "daily_limit" | "not_open" | "not_approved" | "trouble" | null;
}

/** The platform's daily limit for all organizers together; 0 is off. */
export interface PhotoEmailSettings {
  dailyLimit: number;
  usedToday: number;
}
export const PHOTO_EMAIL_LIMIT_MAX = 20_000;

/** `busy`: no answer. It may have sent some of these emails; asking again is safe. `full`: others
 * are sending, so nothing was sent. `refused`: not allowed any more. `ended`: signed out. */
export type BatchRefusal = "busy" | "full" | "refused" | "ended";
export type BatchResult = { ok: true; batch: PhotoEmailBatch } | { ok: false; why: BatchRefusal };

export function refusalFor(status: number | null): BatchRefusal {
  if (status === 401) return "ended";
  if (status === 429) return "full";
  return status === null || status >= 500 ? "busy" : "refused";
}

export type RunEnd = "finished" | "stopped" | "stuck" | BatchRefusal | NonNullable<PhotoEmailBatch["stopped"]>;
export interface RunTotals { sent: number; failed: number; unsure: number }
/** `waiting`: why it has to ask again. */
export interface RunProgress extends RunTotals { waiting: "busy" | "full" | null }
export interface RunResult extends RunTotals { end: RunEnd }

const WAIT_MS = { busy: 5_000, full: 3_000 };
/** How often before giving up. The API answers at once when it is full, and a turn comes up only
 * between two batches of the others: about five minutes. */
const TRIES = { busy: 6, full: 100 };
/** Answers in a row in which nothing was sent and yet somebody is left. */
const IDLE_ANSWERS = 3;

export async function runBatches({ before, count, send, wait, stopped, progress }: Pick<Question, "before" | "count"> & {
  send: () => Promise<BatchResult>;
  wait: (ms: number) => Promise<void>;
  stopped: () => boolean;
  progress: (progress: RunProgress) => void;
}): Promise<RunResult> {
  const totals: RunTotals = { sent: 0, failed: 0, unsure: 0 };
  let answered = 0;
  let lost = false;
  let idle = 0;
  let tries = { busy: 0, full: 0 };
  while (!stopped()) {
    const got = await send().catch((): BatchResult => ({ ok: false, why: "busy" }));
    if (!got.ok) {
      const { why } = got;
      if (why === "refused" || why === "ended") return { ...totals, end: why };
      if (why === "busy") lost = true;
      tries[why] += 1;
      if (tries[why] >= TRIES[why]) return { ...totals, end: why };
      progress({ ...totals, waiting: why });
      await wait(WAIT_MS[why]);
      continue;
    }
    tries = { busy: 0, full: 0 };
    const { batch } = got;
    // The emails of an answer that got lost, which can still be going out after the next one, are
    // only in the event's own count. So from then on that one is used, for no more than the
    // question named: what a colleague sends at the same time is in it too.
    answered += batch.sent;
    totals.sent = lost ? Math.max(answered, Math.min(batch.told - before, count)) : answered;
    totals.failed += batch.failed;
    totals.unsure += batch.unsure;
    progress({ ...totals, waiting: null });
    if (batch.stopped) return { ...totals, end: batch.stopped };
    if (batch.finished) return { ...totals, end: "finished" };
    idle = batch.sent + batch.failed + batch.unsure > 0 ? 0 : idle + 1;
    if (idle >= IDLE_ANSWERS) return { ...totals, end: "stuck" };
  }
  return { ...totals, end: "stopped" };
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

/** How many of them can be told today. The question names this number, and the run stops there. */
const today = (count: number, status: PhotoEmailStatus) => (status.state === "ready" ? Math.min(count, status.leftToday) : 0);
const limited = (status: PhotoEmailStatus) =>
  `Only ${status.leftToday === 1 ? "1 more email" : `${n(status.leftToday)} more emails`} can go out today. The rest can be told tomorrow.`;
const unsureOf = (count: number) => `For ${runners(count)} we can’t tell if the email went out.`;

/** The one figure of the panel, if there is anything to count. */
export function leadOf({ counts, sent }: PhotoEmailStatus): { figure: string; text: string } | null {
  if (counts && counts.waiting > 0) {
    return { figure: n(counts.waiting), text: counts.waiting === 1 ? "runner has photos and hasn’t been told" : "runners have photos and haven’t been told" };
  }
  if (sent > 0) return { figure: n(sent), text: sent === 1 ? "runner told" : "runners told" };
  return counts ? { figure: "Nobody yet", text: counts.withPhotos > 0 ? "has been told" : "has photos to see" } : null;
}

/** What to know under the figure, one sentence each. */
export function linesOf(status: PhotoEmailStatus, processing: number): string[] {
  const { counts, sent } = status;
  if (!counts) return sent > 0 ? [] : ["Here you can email every runner whose photos are ready. Each gets one email."];
  const lines: string[] = [];
  if (counts.waiting > 0) {
    lines.push("Each gets one email that says how many photos we found, with a link to this event’s gallery.");
    if (processing > 0) lines.push(`${n(processing)} ${processing === 1 ? "photo is" : "photos are"} still being processed. A runner is told only once, so you may want to wait.`);
  } else if (sent > 0) {
    lines.push("Runners whose first photos come later can be told then.");
  } else if (counts.withPhotos === 0) {
    lines.push("Once photos are published and matched to runners, you can email those runners here.");
  }
  if (counts.sending > 0) lines.push(`${emails(counts.sending)} ${counts.sending === 1 ? "is" : "are"} going out now.`);
  if (counts.failed > 0) lines.push(`${emails(counts.failed)} could not be sent${counts.canRetry === 0 ? ", after three tries" : ""}.`);
  if (counts.unsure > 0) lines.push(unsureOf(counts.unsure));
  if (status.state === "ready" && status.leftToday < counts.waiting + counts.canRetry) lines.push(limited(status));
  if (counts.leftOut > 0) lines.push(`${runners(counts.leftOut)} can’t be emailed: they asked for no more of these emails, or two runners share one address.`);
  return lines;
}

/** Why nothing can be sent now, or null. */
export function blockedText({ state, counts }: PhotoEmailStatus, platformAdmin: boolean): string | null {
  switch (state) {
    case "ready":
      return null;
    case "off":
      return platformAdmin ? "These emails are switched off." : "These emails are switched off for now. fotosho turns them on.";
    case "daily_limit":
      return counts && counts.waiting + counts.canRetry > 0 ? "Today’s emails are used up. The rest can be told tomorrow." : null;
    case "not_open":
      return "Runners can’t open this event’s gallery now, so they can’t be told.";
    case "not_approved":
      return "You can tell runners once fotosho has approved this event.";
  }
}

/** `count`: how many runners a yes is for, on top of the ones told `before` or whose email was going
 * out: the API counts those too. `retryBefore`: of those whose email went wrong by then; null for
 * runners who were not told yet. */
export interface Question { before: number; count: number; retryBefore: string | null; label: string; title: string; body: string; points: string[] }
const toldOrGoing = ({ sent, counts }: PhotoEmailStatus) => sent + (counts?.sending ?? 0);

/** The box before the first emails, if somebody can be told now. */
export function askFirst(status: PhotoEmailStatus): Question | null {
  const waiting = status.counts?.waiting ?? 0;
  const count = today(waiting, status);
  if (count === 0) return null;
  return {
    before: toldOrGoing(status),
    count,
    retryBefore: null,
    label: `Email ${runners(count)}`,
    title: `Email ${runners(count)}?`,
    body: "Each gets one email that says how many photos we found, with a link to this event’s gallery.",
    points: [
      "Emails can’t be taken back once they are sent.",
      "Each runner is told only once, even if more photos come later.",
      ...(count < waiting ? [limited(status)] : []),
      `It takes ${minutes(count)}. Keep this page open until it’s done.`,
    ],
  };
}

/** The box before trying again, if that can be done now. */
export function askAgain(status: PhotoEmailStatus): Question | null {
  const { counts } = status;
  const count = today(counts?.canRetry ?? 0, status);
  if (!counts || count === 0) return null;
  const { unsure } = counts;
  return {
    before: toldOrGoing(status),
    count,
    retryBefore: counts.asOf,
    label: `Try again (${n(count)})`,
    title: `Email ${runners(count)} again?`,
    body: "We’ll try the emails that didn’t go out.",
    points: unsure > 0 ? [`For ${runners(unsure)} we can’t tell if the first email went out, so some may get a second one.`] : [],
  };
}

/** What a run says while it has to ask again. */
export const WAITING: Record<NonNullable<RunProgress["waiting"]>, string> = {
  busy: "fotosho isn’t answering. We’re trying again.",
  full: "Other organizers are sending emails now. Yours go out as soon as it’s your turn.",
};

/** After these the page can’t show its figures again: a sign-in or an error page would take the
 * place of what the run says, or the whole panel would go, as for an event that is not published
 * any more. So the old figures go, and the next step is a button. */
export const LOST: readonly RunEnd[] = ["busy", "refused", "ended", "not_open"];

const REASON: Record<Exclude<RunEnd, "finished">, string> = {
  stopped: "You stopped. The rest are still waiting.",
  daily_limit: "Today’s emails are used up. The rest can be told tomorrow.",
  trouble: "Emails aren’t going out right now, so we stopped. Try again later.",
  off: "These emails were switched off, so we stopped.",
  not_open: "Runners can’t open this event’s gallery any more, so we stopped.",
  not_approved: "This event isn’t approved any more, so we stopped.",
  stuck: "Someone else may be sending these emails too, so we stopped.",
  busy: "We couldn’t reach fotosho for a while, so we stopped. Reload the page to carry on; nobody is told twice.",
  full: "Other organizers are still sending emails, so we stopped waiting. Try again in a few minutes.",
  refused: "You can’t send these emails any more. Reload the page to see why.",
  ended: "Your sign-in has ended. Sign in again to carry on; nobody is told twice.",
};

/** What a run did, in plain words. */
export function describeRun({ sent, failed, unsure, end }: RunResult): { text: string; error: boolean } {
  const said: string[] = [];
  if (sent > 0) said.push(`${runners(sent)} told.`);
  if (failed > 0) said.push(`${emails(failed)} could not be sent.`);
  if (unsure > 0) said.push(unsureOf(unsure));
  if (end === "finished" && said.length === 0) said.push("Nobody was left to tell.");
  if (end !== "finished") said.push(REASON[end]);
  return { text: said.join(" "), error: failed + unsure > 0 || !["finished", "stopped"].includes(end) };
}

// The link that stops these emails ------------------------------------------------------------

/** The token's shape, as the API accepts it. Anything else is not a link of ours. */
export function stopTokenFrom(value: unknown): string | null {
  return typeof value === "string" && /^[A-Za-z0-9._-]{1,300}$/.test(value) ? value : null;
}
