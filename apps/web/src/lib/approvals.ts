/**
 * P6-067: what fotosho checks before runners see it. The API decides what waits and who may
 * decide; these are the words and the small choices both sides of the screen share.
 */
export type ReviewPartName = "event" | "logo" | "cover";
export type ReviewStatus = "none" | "pending" | "approved" | "rejected";

export interface ReviewPart {
  status: ReviewStatus;
  reason: string | null;
  note: string | null;
  /** Images only: an earlier approved image is what runners see for now. */
  earlierPublic: boolean;
}

export interface EventReview {
  listing: ReviewPart;
  logo: ReviewPart;
  cover: ReviewPart;
  hidden: boolean;
}

export interface Approval {
  eventId: string;
  organizationId: string;
  organizationName: string;
  name: string;
  startsAt: string | null;
  timezoneName: string;
  locationLabel: string | null;
  /** Present for each part that waits, and sent back with the decision. */
  listingVersion: string | null;
  logoVersion: string | null;
  coverVersion: string | null;
  currentLogoVersion: string | null;
  currentCoverVersion: string | null;
  submittedAt: string | null;
  earlierEvents: number;
  ownerEmail: string | null;
}

export interface WaitingPart {
  part: ReviewPartName;
  version: string;
}

/** The word for each part: organizers and admins say banner, the API says cover. */
export const PART_WORD: Record<ReviewPartName, string> = { event: "event", cover: "banner", logo: "logo" };

/** What waits, in the order the screen shows it. */
export function waitingParts(item: Approval): WaitingPart[] {
  const parts: [ReviewPartName, string | null][] = [
    ["event", item.listingVersion],
    ["cover", item.coverVersion],
    ["logo", item.logoVersion],
  ];
  return parts.flatMap(([part, version]) => (version ? [{ part, version }] : []));
}

function wordList(words: readonly string[]): string {
  if (words.length <= 1) return words[0] ?? "";
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** "First event, with a banner", "New banner and logo". */
export function kindLabel(item: Approval): string {
  const parts = waitingParts(item);
  const images = parts.filter((p) => p.part !== "event").map((p) => PART_WORD[p.part]);
  if (parts[0]?.part !== "event") return `New ${wordList(images)}`;
  return images.length ? `First event, with a ${wordList(images)}` : "First event, no banner or logo";
}

/** "Approve event and banner". */
export function approveLabel(item: Approval): string {
  return `Approve ${wordList(waitingParts(item).map((p) => PART_WORD[p.part]))}`;
}

const owned = (name: string) => (/s$/i.test(name) ? `${name}’` : `${name}’s`);

/** The sentence under the event's name: what approving does. */
export function explain(item: Approval): string {
  const parts = waitingParts(item);
  const images = parts.filter((p) => p.part !== "event").map((p) => PART_WORD[p.part]);
  if (parts[0]?.part === "event") {
    const why = item.earlierEvents === 0 ? `This is ${owned(item.organizationName)} first event.` : `${item.organizationName} has no event on the home page.`;
    return `${why} Its link already works. Approving it adds the event to the home page${images.length ? `, with its ${wordList(images)}` : ""}.`;
  }
  const old = images.filter((word) => (word === PART_WORD.cover ? item.currentCoverVersion : item.currentLogoVersion));
  const added = images.filter((word) => !old.includes(word));
  const until = [
    ...(old.length ? [`the old ${wordList(old)} ${old.length > 1 ? "stay" : "stays"} up`] : []),
    ...(added.length ? [`runners don’t see the ${old.length ? "new " : ""}${wordList(added)}`] : []),
  ];
  return `The event is already live. Until you approve, ${wordList(until)}.`;
}

const EVENT_CHECKS = ["The race is real, not a test", "The name, date and city look right", "It isn’t a copy of someone else’s race"];
const IMAGE_CHECKS = ["Nothing graphic, nude or violent", "No other brand’s logo or characters", "It belongs to this race"];

export function checks(item: Approval): string[] {
  const parts = waitingParts(item);
  return [
    ...(parts.some((p) => p.part === "event") ? EVENT_CHECKS : []),
    ...(parts.some((p) => p.part !== "event") ? IMAGE_CHECKS : []),
  ];
}

/** The fixed refusal reasons, as the admin picks them and the organizer reads them. */
const EVENT_REASONS = {
  test_event: "Looks like a test event",
  wrong_details: "Wrong name, date or place",
  not_their_race: "Not their race",
  unsuitable: "Unsuitable for a public page",
} as const;
const IMAGE_REASONS = {
  unsuitable: "Graphic or unsuitable",
  other_brand: "Another brand’s logo or character",
  not_this_race: "Not about this race",
  quality: "Poor quality",
} as const;

export function reasonsFor(part: ReviewPartName): [string, string][] {
  return Object.entries(part === "event" ? EVENT_REASONS : IMAGE_REASONS);
}

const OWNER_REASONS: Record<string, string> = {
  test_event: "it looks like a test event",
  wrong_details: "the name, date or place looks wrong",
  not_their_race: "we could not confirm that this is your race",
  unsuitable: "it is not suitable for a public page",
  other_brand: "it shows another company’s logo or photo",
  not_this_race: "it does not match this race",
  quality: "it is blurred, too small or cut off",
};

export function ownerReason(reason: string | null): string {
  return (reason && OWNER_REASONS[reason]) || "it can’t be shown as it is";
}

/** "5 hours ago", from the time it was sent. */
export function sentAgo(iso: string | null, now: Date): string {
  if (!iso) return "Sent";
  const minutes = Math.max(0, Math.floor((now.getTime() - Date.parse(iso)) / 60_000));
  const say = (n: number, unit: string) => `Sent ${n} ${unit}${n === 1 ? "" : "s"} ago`;
  if (minutes < 1) return "Sent just now";
  if (minutes < 60) return say(minutes, "minute");
  if (minutes < 48 * 60) return say(Math.floor(minutes / 60), "hour");
  return say(Math.floor(minutes / (24 * 60)), "day");
}

/** The chosen event, else the one that has waited longest. */
export function pickApproval(items: readonly Approval[], id: string | null): Approval | null {
  return items.find((item) => item.eventId === id) ?? items[0] ?? null;
}

export interface ReviewNotice {
  part: ReviewPartName;
  state: "waiting" | "refused";
  value: ReviewPart;
}

/**
 * The parts of one organizer event that need a word: waiting (once published) or refused. The
 * images of a refused event are not with fotosho until the event is sent again, so they are
 * not called waiting.
 */
export function reviewNotices(event: { status: string; review?: EventReview | null }): ReviewNotice[] {
  const review = event.review;
  if (!review || review.hidden || event.status === "archived") return [];
  const parts: [ReviewPartName, ReviewPart][] = [["event", review.listing], ["cover", review.cover], ["logo", review.logo]];
  return parts.flatMap(([part, value]): ReviewNotice[] => {
    if (value.status === "rejected") return [{ part, state: "refused", value }];
    if (value.status === "pending" && event.status === "published" && review.listing.status !== "rejected") return [{ part, state: "waiting", value }];
    return [];
  });
}
