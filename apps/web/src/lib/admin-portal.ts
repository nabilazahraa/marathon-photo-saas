/**
 * P6-040: display helpers for the platform admin portal (round 35). Display only: every figure
 * is one the API returns, or a count of the rows a page has already loaded. They never compute a
 * fee, a payout amount or a figure in another currency. Fotosho's 20% (owner decision,
 * 17 December 2026) is stated in words, as the round 16 overview and the Sales page do; the API
 * does not take it yet.
 */
import type { AdminMoney, AdminOverview } from "./admin-overview.ts";
import type { AdminFailedJob } from "./failed-jobs.ts";
import type { NavItem } from "./roles.ts";
import { money } from "./org-payouts.ts";

/** The admin sidebar: six links, the first one the section root. */
export const ADMIN_NAV: NavItem[] = [
  { href: "/dashboard/admin", label: "Overview and organizations" },
  { href: "/dashboard/admin/approvals", label: "Approvals" },
  { href: "/dashboard/admin/events", label: "All events" },
  { href: "/dashboard/admin/activity", label: "Activity" },
  { href: "/dashboard/admin/jobs", label: "Failed jobs" },
  { href: "/dashboard/admin/statistics", label: "Statistics" },
  { href: "/dashboard/admin/payouts", label: "Organizer payouts" },
];

/** The same words as the Sales page (P6-030): the rule, and that the amounts are before it. */
export const FEE_WORDS =
  "Fotosho’s fee is 20% of each sale, on what the runner paid after any coupon; a refund returns its fee. The amounts here are before the fee.";

export type Tone = "ok" | "wait" | "bad" | "off" | "plain";

/** Status tag colour: organizations and events. */
export function statusTag(status: string): Tone {
  if (status === "active" || status === "published") return "ok";
  if (status === "pending") return "wait";
  if (status === "suspended") return "bad";
  if (status === "closed" || status === "archived") return "off";
  return "plain";
}

/** Organizations waiting for approval, counted from the list the page loaded. */
export function waitingForApproval(orgs: readonly { status: string }[]): number {
  return orgs.filter((org) => org.status === "pending").length;
}

export interface Transition {
  status: "active" | "suspended" | "closed";
  label: string;
  /** Approve and Reactivate move an organization forward: ink, never lime. */
  ink: boolean;
}

/** The status changes the API allows from each status (the database checks them again). */
export function transitions(status: string): Transition[] {
  if (status === "pending") return [{ status: "active", label: "Approve", ink: true }, { status: "closed", label: "Close", ink: false }];
  if (status === "active") return [{ status: "suspended", label: "Suspend", ink: false }, { status: "closed", label: "Close", ink: false }];
  if (status === "suspended") return [{ status: "active", label: "Reactivate", ink: true }, { status: "closed", label: "Close", ink: false }];
  return [];
}

/**
 * The owner column. The database takes an owner invitation only for pending and active
 * organizations, so the form shows only there; suspended and closed ones say why not.
 */
export function ownerInvite(status: string): { kind: "form" } | { kind: "note"; text: string } {
  if (status === "pending" || status === "active") return { kind: "form" };
  if (status === "suspended") return { kind: "note", text: "Reactivate it first to invite an owner" };
  if (status === "closed") return { kind: "note", text: "Closed: no changes" };
  return { kind: "note", text: "No owner invitation for this status" };
}

/** The needs-you "Owed to organizers" cell: the first currency's balance, then the others. */
export function owedSummary(rows: readonly AdminMoney[]): { lead: string; more: string } {
  const [head, ...rest] = rows;
  if (!head) return { lead: "None yet", more: "" };
  return {
    lead: money(head.balanceMinor, head.currency),
    more: rest.map((row) => money(row.balanceMinor, row.currency)).join(", "),
  };
}

export interface CountGroup {
  title: string;
  rows: [string, number][];
}

/** The platform's (or an organization's, or an event's) counts, grouped by what they are about. */
export function countGroups(data: AdminOverview, scope: "platform" | "organization" | "event"): CountGroup[] {
  const first: [string, number][] =
    scope === "platform" ? [["Organizations", data.organizations], ["Events", data.events]]
      : scope === "organization" ? [["Events", data.events]] : [];
  return [
    { title: scope === "platform" ? "Organizations and events" : "Events",
      rows: [...first, ["Live events", data.liveEvents], ["Drafts", data.draftEvents], ["Archived", data.archivedEvents]] },
    { title: "People", rows: [["Active staff", data.staff], ["Active registrations", data.registrations]] },
    { title: "Photos", rows: [["Photo records", data.photos], ["Published photos", data.publishedPhotos],
      ["Processing jobs", data.processingJobs], ["Failed processing / validation", data.failedJobs]] },
    { title: "Orders", rows: [["Orders", data.orders]] },
  ];
}

/** The test-mode sentence under Sales and balances, as the page had it before. */
export function moneyNote(data: AdminOverview, event: boolean): string {
  const base = data.testOrders > 0
    ? `Recorded platform collections, by currency. Includes ${data.testOrders.toLocaleString("en-GB")} test-mode orders; these are simulated payments.`
    : "Recorded platform collections, by currency. Includes all recorded orders; live payments require the configured payment provider.";
  return event ? `${base} Organizer payouts are recorded per organization and are not allocated to individual events.` : base;
}

/** A job the page may offer to retry: a dead-lettered upload cleanup the API marks retryable. */
export function canRetry(job: AdminFailedJob): boolean {
  return job.retryable && job.category === "upload_cleanup";
}

/** The failed-jobs summary row, counted from the page the API returned. */
export function jobSummary(jobs: readonly AdminFailedJob[]): { retry: number; failed: number; deadLetter: number } {
  return {
    retry: jobs.filter(canRetry).length,
    failed: jobs.filter((job) => job.status === "failed").length,
    deadLetter: jobs.filter((job) => job.status === "dead_letter").length,
  };
}

/** "2 / 5", "3", or "None" when the job records no attempts. */
export function attemptsLabel(job: Pick<AdminFailedJob, "attemptCount" | "maxAttempts">): string {
  if (job.attemptCount === null) return "None";
  return job.maxAttempts ? `${job.attemptCount} / ${job.maxAttempts}` : String(job.attemptCount);
}
