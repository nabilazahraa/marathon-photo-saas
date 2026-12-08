/**
 * P5-005 platform collection and organizer payouts: types and money helpers.
 *
 * Runners' payments land in the platform's account (owner decision, 8 December 2026);
 * every sale belongs to the organizer, and platform admins record manual payouts.
 * Amounts travel as minor-unit strings so bigint values keep their precision.
 */

export interface EventPayments {
  eventId: string;
  enabled: boolean;
  currency: string | null;
  collectedBy: "platform";
  providerReady: boolean;
}

export interface Balance {
  currency: string;
  salesMinor: string;
  refundedMinor: string;
  paidOutMinor: string;
  /** May be negative when a refund succeeds after a payout. */
  balanceMinor: string;
  /** Requested or pending refunds: promised back to runners, not available for payout. */
  pendingRefundMinor: string;
}

export interface Payout {
  id: string;
  currency: string;
  amountMinor: string;
  paidOn: string;
  transferReference: string;
  createdAt: string;
}

export interface OrganizerPayouts {
  organizationId: string;
  balances: Balance[];
  payouts: Payout[];
}

const MAJOR = /^(\d{1,15})(?:\.(\d{1,2}))?$/;

/** "1500", "1500.5" or "1500.50" in major units to a minor-unit integer string, or null. */
export function majorToMinor(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const match = MAJOR.exec(value.trim().replace(/,/g, ""));
  if (!match) return null;
  const minor = BigInt(match[1] ?? "0") * 100n + BigInt((match[2] ?? "").padEnd(2, "0") || "0");
  return minor > 0n ? minor.toString() : null;
}

/** Minor units as "PKR 1,500.00", with a leading minus for negative balances. */
export function formatSignedMinor(minor: string, currency: string): string {
  const value = BigInt(minor);
  const negative = value < 0n;
  const abs = negative ? -value : value;
  const whole = (abs / 100n).toLocaleString("en-US");
  return `${negative ? "-" : ""}${currency} ${whole}.${(abs % 100n).toString().padStart(2, "0")}`;
}
