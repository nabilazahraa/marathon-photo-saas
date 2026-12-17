/**
 * P6-029: the wording of the event Gallery mode page, from the approved round 25 boards
 * (StaffEventGallery-5c7v, StaffEventGallerySwitch-q4qo, StaffEventGalleryStates-5vtv). Pure
 * functions of what the page loads, so every line can be tested.
 *
 * Each claim was checked against the API before it was written here:
 * - Switching (PUT .../gallery-mode, orders_routes.set_gallery_mode) changes only the mode: it
 *   revokes no download entitlement, refunds nothing, and leaves prices and selling as they are.
 * - Downloads (entitlements_routes) need a live entitlement and a published event, never a mode,
 *   so photos already bought or got free stay with the runner in every mode.
 * - Free: placing an order grants the all-event entitlement (grant_free_access), which covers
 *   photos added later. The database grants free access only while the event is free (0021).
 * - Prepaid: new orders are refused (prepaid_gallery) and nothing is granted; vouchers
 *   (FR-PAY-08) do not exist yet.
 * - Leaving Paid: an order whose checkout has not started is refused at checkout
 *   (gallery_mode_changed, worded by lib/orders.ts); a started checkout resumes, and the
 *   provider's confirmation still pays the order and grants its photos (payment_webhook_routes).
 * - Coupons: checked and applied only while the gallery is Paid (coupons_routes, orders_routes).
 * - Fee: the 20% is the owner's decision of 17 December 2026 and is stated in words only, as the
 *   round 16 overview does. Whether Free and Prepaid galleries carry a fee is still open, so the
 *   page says so instead of "no fee". No amount is worked out here.
 */
import { formatMinor } from "../components/format.ts";
import { formatMoneyShort } from "./organizer-dashboard.ts";
import type { Price } from "./types.ts";

export type GalleryMode = "paid" | "free" | "prepaid";

/** The order the modes are listed in, as on the boards. */
export const MODES: readonly GalleryMode[] = ["paid", "free", "prepaid"];

export const MODE_LABEL: Record<GalleryMode, string> = { paid: "Paid", free: "Free", prepaid: "Prepaid" };

export function parseGalleryMode(value: unknown): GalleryMode | null {
  return value === "paid" || value === "free" || value === "prepaid" ? value : null;
}

/** The event's prices by kind; null when they could not be loaded. */
export interface ModePrices {
  single: Price | null;
  bundle: Price | null;
}

export function pricesOf(items: readonly Price[]): ModePrices {
  const find = (kind: string) => items.find((price) => price.productKind === kind) ?? null;
  return { single: find("single_photo"), bundle: find("all_event_photos") };
}

/** What the page knows about the event; null parts could not be loaded. */
export interface ModeFacts {
  mode: GalleryMode;
  published: boolean;
  prices: ModePrices | null;
  /** Selling (GET .../payments): on or off, and its currency. */
  selling: { enabled: boolean; currency: string | null } | null;
}

const hasPrices = (prices: ModePrices | null): prices is ModePrices =>
  prices !== null && (prices.single !== null || prices.bundle !== null);

/** "<single price> a photo, or <package price> for all of them", or the one that is set. */
export function priceText(prices: ModePrices): string {
  const parts: string[] = [];
  if (prices.single) parts.push(`${formatMoneyShort(prices.single.priceMinor, prices.single.currency)} a photo`);
  if (prices.bundle) parts.push(`${formatMoneyShort(prices.bundle.priceMinor, prices.bundle.currency)} for all of them`);
  return parts.join(", or ");
}

export const PREPAID_CATCH = "Race vouchers aren’t available yet, so no runner can buy photos or get them free.";
export const FEE_OPEN = "How Free and Prepaid galleries are charged is still to be decided.";

/** The strip's first cell: the mode now, what it means, and what follows from it. */
export function modeNow(facts: ModeFacts): { name: string; what: string; then: string } {
  const name = MODE_LABEL[facts.mode];
  if (facts.mode === "free") {
    return { name, what: "Runners get their photos free", then: "Each one taps Get my photos once and gets all of them." };
  }
  if (facts.mode === "prepaid") return { name, what: "Photos come with the race entry", then: PREPAID_CATCH };
  const then =
    facts.prices === null
      ? "Your prices couldn’t be loaded. Reload to try again."
      : hasPrices(facts.prices)
        ? `At your prices: ${priceText(facts.prices)}.`
        : "No prices yet, so nothing can be bought.";
  return { name, what: "Runners buy their photos", then };
}

/** The strip's last cell: selling on or off. */
export function sellingText(selling: ModeFacts["selling"]): { strong: string; rest: string } {
  if (selling === null) return { strong: "Selling", rest: " couldn’t be loaded." };
  if (!selling.enabled) return { strong: "Selling is off.", rest: "" };
  return { strong: "Selling is on", rest: selling.currency ? ` in ${selling.currency}.` : "." };
}

/** What each mode means, and its fee or catch, on its radio row. */
export const MODE_WHAT: Record<GalleryMode, string> = {
  paid: "Runners buy single photos or all their photos at your prices.",
  free: "Every registered runner gets all their photos at no charge, including any added later.",
  prepaid: "Photos are included in the race entry. Runners get access through vouchers; nothing is sold here.",
};

export function modeFact(mode: GalleryMode): { text: string; bad: boolean } {
  if (mode === "paid") return { text: "Fotosho takes 20% of each sale.", bad: false };
  if (mode === "free") return { text: `Nothing is sold. ${FEE_OPEN}`, bad: false };
  return { text: "Race vouchers aren’t available yet, so in this mode no runner can buy photos or get them free.", bad: true };
}

/**
 * The runner's banner in each mode, as the gallery prints it today (GalleryShopView.tsx): the
 * page draws it as a preview with a dashed outline, never as a real button. In Paid the button
 * is "Buy all my photos" when the package has a price, otherwise the buy bar's "Buy now".
 */
export function runnersSee(mode: GalleryMode, facts: Pick<ModeFacts, "prices" | "selling">): { line: string; button: string | null } {
  if (mode === "free") return { line: "The organizer has made this event’s photos free for every runner.", button: "Get my photos" };
  if (mode === "prepaid") return { line: "Photos for this event are prepaid. Access comes with your race voucher.", button: null };
  const { prices, selling } = facts;
  if (prices === null || selling === null) return { line: "Your prices couldn’t be loaded, so this preview is left out.", button: null };
  if (!hasPrices(prices)) return { line: "Previews only: nothing is for sale until you set prices.", button: null };
  if (!selling.enabled) return { line: "Previews only: nothing is for sale until selling is on.", button: null };
  const { single, bundle } = prices;
  const line = single
    ? `${formatMinor(single.priceMinor, single.currency)} each${bundle ? ` · or all your photos for ${formatMinor(bundle.priceMinor, bundle.currency)}` : ""}`
    : `All your photos for ${formatMinor((bundle as Price).priceMinor, (bundle as Price).currency)}, including any added later`;
  return { line, button: bundle ? "Buy all my photos" : "Buy now" };
}

/** Notes under the strip: why nothing can be bought in a Paid gallery, or that the event isn't live. */
export function modeWarnings(facts: ModeFacts): { key: "unpublished" | "no-prices" | "selling-off"; text: string }[] {
  const out: { key: "unpublished" | "no-prices" | "selling-off"; text: string }[] = [];
  if (!facts.published) {
    out.push({ key: "unpublished", text: "This event isn’t published, so runners can’t get or download photos, whichever mode you choose." });
  }
  if (facts.mode === "paid" && facts.prices !== null && !hasPrices(facts.prices)) {
    out.push({ key: "no-prices", text: "Nothing is for sale yet: runners see previews only." });
  } else if (facts.mode === "paid" && facts.selling !== null && !facts.selling.enabled) {
    out.push({ key: "selling-off", text: "Runners can’t buy until selling is on." });
  }
  return out;
}

const KEEP_BOUGHT = "Runners who bought photos keep them. Switching doesn’t refund anyone; refunds are on Sales and refunds.";
const KEEP_ALL = "Runners who already have photos keep them, whether they bought them or got them free. Switching doesn’t refund anyone.";
const NOT_STARTED =
  "An order whose payment hasn’t started can’t go on to payment: the runner is told “The organizer changed how this gallery is sold. Reload the page.”";
const STARTED =
  "A runner already on the payment page can still finish paying, and gets those photos once the payment is confirmed. Refund them on Sales and refunds if you need to.";

/** What changes for runners when the gallery switches from one mode to another. */
export function switchLines(from: GalleryMode, to: GalleryMode, facts: Pick<ModeFacts, "prices" | "selling">): string[] {
  if (from === to) return [];
  const lines: string[] = [from === "paid" ? KEEP_BOUGHT : KEEP_ALL];
  if (to === "free") {
    lines.push("Every registered runner can tap Get my photos and get all their photos, including any added later.");
  } else if (to === "prepaid") {
    lines.push(
      "Runners see “Photos for this event are prepaid. Access comes with your race voucher.” Race vouchers aren’t available yet, so no runner can buy photos or get them free.",
    );
    if (from === "free") lines.push("Runners who haven’t tapped Get my photos yet can’t get them any more.");
  } else {
    const who = from === "free" ? "Everyone else buys" : "Runners buy";
    const { prices, selling } = facts;
    if (prices === null || selling === null) {
      lines.push(`${who} at the prices on Prices and fees, while selling is on.`);
    } else if (!hasPrices(prices)) {
      lines.push("No prices are set, so runners see previews only until you set them on Prices and fees.");
    } else if (!selling.enabled) {
      lines.push("Selling is off, so runners see previews only until you turn it on in Sales and refunds.");
    } else {
      lines.push(`${who} at your prices: ${priceText(prices)}.`);
    }
    lines.push("Fotosho takes 20% of each sale. Your coupons work while the gallery is Paid.");
  }
  if (from === "paid") {
    lines.push(NOT_STARTED, STARTED);
    lines.push(to === "free" ? `Coupons stop working. Nothing is sold. ${FEE_OPEN}` : "Coupons stop working.");
    if (to === "free") lines.push("If you switch back to Paid later, runners who got photos free keep them.");
  } else if (to === "free") {
    lines.push(`Nothing is sold. ${FEE_OPEN}`);
  }
  return lines;
}

/** Before you switch: the rules that hold in every mode. */
export const KEY_RULES: readonly { term: string; text: string }[] = [
  { term: "What runners have stays theirs", text: "Photos already paid for, or got free, stay with the runner in every mode." },
  {
    term: "Orders not yet paying are checked again",
    text: "After a switch away from Paid, an order whose payment hasn’t started is refused and the runner is asked to reload. A payment already started can finish.",
  },
  { term: "Prices and selling stay", text: "Changing the mode doesn’t change prices or turn selling on or off." },
  { term: "Coupons", text: "Work only while the gallery is Paid." },
  { term: "Who can change it", text: "Owners, admins and billing staff on this event." },
];

/** "1,284", never negative. */
export const countText = (value: number): string => Math.max(0, Math.trunc(value)).toLocaleString("en-GB");
