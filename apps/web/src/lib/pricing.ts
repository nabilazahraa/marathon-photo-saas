/**
 * P6-028 (round 24, Prices and fees): the sentences the prices page builds from real data, as
 * pure functions. Amounts are minor units (strings from the API, or bigints from typed
 * prices). Fotosho's 20% fee (owner decision, 17 December 2026) appears only as words: no fee
 * or payout amount is worked out here, because the API still runs the old fee contracts and
 * how the fee is rounded is still open.
 */
import { formatMoneyShort } from "./organizer-dashboard.ts";

/** Fotosho's share of each sale (owner decision, 17 December 2026). Shown as words only. */
export const FEE_PERCENT = 20;

export type GalleryMode = "free" | "prepaid" | "paid";

/** A saved or typed price: minor units and its currency. */
export interface PriceAmount {
  minor: bigint;
  currency: string;
}

/** A saved price from the API as a PriceAmount, or null when it is missing or malformed. */
export function priceAmount(price: { priceMinor: string; currency: string } | null | undefined): PriceAmount | null {
  if (!price || !/^\d{1,19}$/.test(price.priceMinor)) return null;
  return { minor: BigInt(price.priceMinor), currency: price.currency };
}

/** "USD 12" or "USD 1,250.50": thousands commas, no ".00" (round 24 proposal). */
export function money(amount: PriceAmount): string {
  return formatMoneyShort(amount.minor.toString(), amount.currency);
}

/**
 * The fewest photos, not yet owned, for which the gallery offers the all-photos package: it
 * is offered once it costs less than those photos bought singly (gallery-shop.ts,
 * packageWorthOffering), and the gallery says it costs less once that many are ticked
 * (packageBeatsSelection). Null when single photos cost nothing, so it is never offered.
 */
export function packageThreshold(single: bigint, pkg: bigint): bigint | null {
  if (single <= 0n) return null;
  return pkg / single + 1n;
}

const photos = (n: bigint) => (n === 1n ? "1 single photo" : `${n} single photos`);

/**
 * The line under the package row: when runners are offered the package and when their gallery
 * says it costs less. Empty unless both products are offered in the same currency.
 */
export function packageLine(single: PriceAmount | null, pkg: PriceAmount | null): string {
  if (!single || !pkg || single.currency !== pkg.currency) return "";
  const n = packageThreshold(single.minor, pkg.minor);
  if (n === null) return "Single photos cost nothing, so runners are never offered all their photos.";
  if (n === 1n) {
    return "Costs less than one single photo, so every runner with a photo is offered it, and their gallery says it costs less from the first photo they tick.";
  }
  const same = n - 1n;
  const compare = pkg.minor % single.minor === 0n ? `Costs the same as ${photos(same)}` : `Costs less than ${photos(n)}`;
  return `${compare}, so it is offered only to runners with ${n} or more photos they don’t have yet. Once one ticks ${n}, their gallery says it costs less to buy all of them.`;
}

export interface RunnerLine {
  /** Who sees it, or null for everyone. */
  when: string | null;
  text: string;
}

/** What runners see above their photos in a Paid gallery, from the saved prices. */
export function runnerLines(single: PriceAmount | null, pkg: PriceAmount | null): RunnerLine[] {
  if (single && pkg) {
    // Different currencies (an older price list): nothing to compare, so the package is offered
    // to every runner with photos left and never said to cost less.
    if (single.currency !== pkg.currency) {
      return [{ when: "Any runner with a photo they don’t own yet", text: `${money(single)} each, or all your photos for ${money(pkg)}` }];
    }
    const n = packageThreshold(single.minor, pkg.minor);
    if (n === null) return [{ when: null, text: `Tick the photos you want. ${money(single)} each.` }];
    const lines: RunnerLine[] = [];
    // Counted like the package line: photos the runner doesn't own yet.
    if (n > 1n) lines.push({ when: `A runner with ${n - 1n} or fewer photos they don’t own yet`, text: `${money(single)} each` });
    lines.push({
      when: n === 1n ? "Any runner with a photo they don’t own yet" : `With ${n} or more they don’t own yet`,
      text: `${money(single)} each, or all your photos for ${money(pkg)}`,
    });
    lines.push({
      when: n === 1n ? "From the first photo they tick" : `Once they tick ${n} or more`,
      text: `Costs less: all your photos for ${money(pkg)}`,
    });
    return lines;
  }
  if (single) return [{ when: null, text: `Tick the photos you want. ${money(single)} each.` }];
  if (pkg) return [{ when: null, text: `All your photos for ${money(pkg)}, including any added later` }];
  return [{ when: null, text: "Nothing to buy: runners see previews of their photos only." }];
}

export interface StandCell {
  n: string;
  what: string;
  then: string;
}

/** The strip's first cell: what runners pay, or that the gallery doesn't charge. */
export function priceCell(mode: GalleryMode, single: PriceAmount | null, pkg: PriceAmount | null): StandCell {
  if (mode !== "paid") {
    const kept = single || pkg
      ? "Your saved prices stay, for if you switch the gallery to Paid."
      : "Prices you save here apply if you switch the gallery to Paid.";
    return mode === "free" ? { n: "Free", what: "Not charged", then: kept } : { n: "Prepaid", what: "Not charged here", then: kept };
  }
  if (single && pkg) return { n: money(single), what: "Each photo", then: `Or ${money(pkg)} for all of a runner’s photos.` };
  if (single) return { n: money(single), what: "Each photo", then: "All of a runner’s photos isn’t for sale." };
  if (pkg) return { n: money(pkg), what: "All of a runner’s photos", then: "Single photos aren’t for sale." };
  return { n: "None", what: "Nothing for sale yet", then: "Tick a product below and give it a price." };
}

/**
 * The strip's second cell: the 20% rule as words, as the round 16 overview shows it. It
 * promises no payout share: today the organizer balance is credited with the full net sales
 * and the fee contracts are invoiced separately. A Free or Prepaid gallery sells nothing;
 * whether those galleries carry a fee is still open, so it says so instead of settling it.
 */
export function feeCell(mode: GalleryMode): StandCell {
  if (mode !== "paid") {
    return { n: "No fee", what: mode === "free" ? "Nothing is sold" : "Nothing is sold here", then: "How Free and Prepaid galleries are charged is still to be decided." };
  }
  return { n: `${FEE_PERCENT}%`, what: "Fotosho’s fee", then: "Of what each runner pays, after coupons." };
}

/** The Fotosho's fee section, by gallery mode: the rate and its notes only in a Paid gallery. */
export interface FeeSection {
  /** The note under the heading, or null. */
  note: string | null;
  /** The rate set large, or null. */
  rate: { n: string; what: string } | null;
  /** In a Free or Prepaid gallery, the open question in place of the rate. */
  open: string | null;
}

export function feeSection(mode: GalleryMode): FeeSection {
  if (mode !== "paid") return { note: null, rate: null, open: "How Free and Prepaid galleries are charged is still to be decided." };
  return { note: "Taken from each sale. No other charges for this event.", rate: { n: `${FEE_PERCENT}%`, what: "of what each runner pays, after coupons" }, open: null };
}

/** How the fee works: the rule, refunds, Free and Prepaid (open), and, in a Paid gallery only, no other charges. */
export function feeKey(mode: GalleryMode): Array<{ term: string; detail: string }> {
  const rows = [
    { term: `${FEE_PERCENT}% of what the runner pays`, detail: "After any coupon: the fee is on the price the runner paid." },
    { term: "Refunds", detail: "When a sale is refunded, its fee is returned with it." },
    { term: "Free and prepaid galleries", detail: "Nothing is sold. How these galleries are charged is still to be decided." },
  ];
  if (mode === "paid") rows.push({ term: "Nothing else", detail: "No charge for uploads, photos or runners." });
  return rows;
}

/** Selling as the payments setting says: on in a currency, off, or not loaded. */
export type Selling = { on: true; currency: string } | { on: false } | null;

export interface SellingLine {
  /** Set in bold: "Selling is on", "Selling is off." or null. */
  lead: string | null;
  rest: string;
  /** The page to go to: Sales and refunds (selling) or Gallery mode. */
  link: "sales" | "gallery-mode";
}

/** The strip's last cell: whether runners can buy, and where that is changed. */
export function sellingLine(mode: GalleryMode, selling: Selling, offered: boolean): SellingLine {
  if (mode === "free") {
    return { lead: null, rest: "The gallery is Free, so these prices aren’t charged: every registered runner gets all their photos at no charge.", link: "gallery-mode" };
  }
  if (mode === "prepaid") {
    return { lead: null, rest: "The gallery is Prepaid: photos come with the race entry and nothing is sold here.", link: "gallery-mode" };
  }
  const paid = "The gallery is Paid, so runners buy at these prices.";
  if (selling === null) return { lead: null, rest: `Selling status didn’t load. Saving still checks it. ${paid}`, link: "sales" };
  if (!selling.on) return { lead: "Selling is off.", rest: `Runners can’t buy until you turn it on in Sales and refunds. ${paid}`, link: "sales" };
  if (!offered) return { lead: "Selling is on", rest: `in ${selling.currency}, but nothing is for sale: runners see previews of their photos only.`, link: "sales" };
  return { lead: "Selling is on", rest: `in ${selling.currency}. ${paid}`, link: "sales" };
}

/** One currency of the event's sales, as the sales summary returns it. */
export interface SalesInCurrency {
  currency: string;
  paidOrders: number;
  salesMinor: string;
  refundedMinor: string;
  netMinor: string;
}

export interface LedgerRow {
  label: string;
  value: string;
}

/**
 * The sales so far in one currency, as the API reports them: paid by runners, refunded and
 * net sales. No fee or "yours" row: those amounts are not worked out until the backend
 * charges the 20% and the rounding is decided.
 */
export function salesLedger(total: SalesInCurrency): LedgerRow[] {
  const orders = Math.max(0, total.paidOrders);
  const refunded = BigInt(total.refundedMinor);
  return [
    { label: `Paid by runners, ${orders.toLocaleString("en-GB")} ${orders === 1 ? "order" : "orders"}`, value: formatMoneyShort(total.salesMinor, total.currency) },
    { label: "Refunded", value: refunded > 0n ? `−${formatMoneyShort(total.refundedMinor, total.currency)}` : formatMoneyShort("0", total.currency) },
    { label: "Net sales", value: formatMoneyShort(total.netMinor, total.currency) },
  ];
}
