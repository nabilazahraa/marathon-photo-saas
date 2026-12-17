/**
 * P6-034: display helpers for the organization Payouts page (round 30). Display only: every
 * figure shown is one the API returns (GET /v1/organizer/organizations/{id}/payouts); these
 * helpers format them, pick the newest payout and size the paid-out/still-owed bar. They never
 * compute a fee, a payout amount or a figure in another currency.
 */
import type { Balance, Payout } from "./payouts.ts";

/** "PKR 923,000", or "PKR 1,500.05" when there are cents; a leading minus below zero. */
export function money(minor: string, currency: string): string {
  const value = BigInt(minor);
  const negative = value < 0n;
  const abs = negative ? -value : value;
  const whole = (abs / 100n).toLocaleString("en-GB");
  const cents = abs % 100n;
  return `${negative ? "−" : ""}${currency} ${whole}${cents === 0n ? "" : `.${cents.toString().padStart(2, "0")}`}`;
}

export function isBelowZero(minor: string): boolean {
  return BigInt(minor) < 0n;
}

export function isZero(minor: string): boolean {
  return BigInt(minor) === 0n;
}

const PAID_ON = /^(\d{4})-(\d{2})-(\d{2})$/;

/** A payout's paid-on day ("2026-12-15") as "15 Dec 2026"; anything else is shown as sent. */
export function paidOnLabel(paidOn: string): string {
  const match = PAID_ON.exec(paidOn);
  if (!match) return paidOn;
  const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  if (Number.isNaN(date.getTime())) return paidOn;
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

/** The newest payout: the API lists them newest first (paid_on, then created_at). */
export function lastPayout(payouts: readonly Payout[]): Payout | null {
  return payouts[0] ?? null;
}

export interface BarShares {
  /** Percent of the bar, to two places: paid out to the organization. */
  paid: number;
  /** Percent of the bar: still owed (the API balance). */
  owed: number;
}

/**
 * The split bar's two widths. The API balance is sales minus confirmed refunds minus payouts,
 * so paid out plus the balance is the bar's whole. No bar below zero or with nothing sold;
 * the widths are drawing only and never printed as figures.
 */
export function barShares(balance: Balance): BarShares | null {
  const paid = BigInt(balance.paidOutMinor);
  const owed = BigInt(balance.balanceMinor);
  if (paid < 0n || owed < 0n) return null;
  const whole = paid + owed;
  if (whole === 0n) return null;
  const paidShare = Number((paid * 10000n) / whole) / 100;
  return { paid: paidShare, owed: Math.round((100 - paidShare) * 100) / 100 };
}

/** The line under an "Owed to you" figure. */
export function owedNote(balance: Balance): string {
  if (isBelowZero(balance.balanceMinor)) return "A refund went through after a payout. It comes off your next payout.";
  if (isZero(balance.balanceMinor)) return "Nothing owed right now";
  return "After refunds and payouts";
}

/** Per currency, what has been paid out in all (the API's own total, not a sum of the list). */
export function paidOutTotals(balances: readonly Balance[]): { currency: string; minor: string }[] {
  return balances
    .filter((row) => !isZero(row.paidOutMinor))
    .map((row) => ({ currency: row.currency, minor: row.paidOutMinor }));
}

/** The API returns at most this many payouts, newest first. */
export const PAYOUT_LIST_LIMIT = 200;
