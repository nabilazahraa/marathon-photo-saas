import { ownerReason, PART_WORD, reviewNotices, type EventReview, type ReviewPart, type ReviewPartName } from "../lib/approvals.ts";
import "./review-notices.css";

const TITLE = {
  waiting: (part: ReviewPartName) => `Your ${PART_WORD[part]} is being checked`,
  refused: (part: ReviewPartName) => `Your ${PART_WORD[part]} wasn’t approved`,
};

function waitingText(part: ReviewPartName): string {
  return part === "event"
    ? "fotosho checks a company’s first event before it shows on the home page and in search. Its page already opens for anyone who has the link. We’ll email the organization’s owner when it’s approved. You don’t need to do anything."
    : `fotosho checks every new ${PART_WORD[part]} before it goes public. We’ll email the organization’s owner when it’s approved. You don’t need to do anything.`;
}

function refusedText(part: ReviewPartName, value: ReviewPart, status: string): string {
  if (part !== "event") return `Upload another ${PART_WORD[part]} and we’ll check it again.`;
  return status === "published"
    ? "Correct the event’s details and it comes back to us by itself, with any new banner or logo. Its page still opens for anyone who has the link."
    : "Correct the event’s details, then publish it again.";
}

/**
 * P6-067: what fotosho is checking or has refused, and whether it has hidden the event, on the
 * organizer's Overview and Branding pages. `only` keeps the Branding page to its
 * pictures, and to a refused event, which holds them back.
 */
export function ReviewNotices({ event, only }: {
  event: { status: string; review?: EventReview | null };
  only?: "images";
}) {
  const notices = reviewNotices(event).filter((notice) => only !== "images" || notice.part !== "event" || notice.state === "refused");
  if (event.review?.hidden) {
    return (
      <section className="hm-rev hm-rev--bad" aria-label="Hidden by fotosho">
        <span className="hm-rev__tag">Hidden</span>
        <h2>fotosho has hidden this event</h2>
        <p>Runners can’t open it, sign in or download photos until it is shown again. Nothing has been deleted. Write to <a className="hm-link" href="mailto:hello@fotosho.co">hello@fotosho.co</a> to find out why.</p>
      </section>
    );
  }
  return notices.map(({ part, state, value }) => (
    <section key={part} className={`hm-rev${state === "refused" ? " hm-rev--bad" : ""}`} aria-label={TITLE[state](part)}>
      <span className="hm-rev__tag">{state === "refused" ? "Not approved" : "Being checked"}</span>
      <h2>{TITLE[state](part)}</h2>
      {state === "refused" ? (
        <>
          <p><strong>Reason: {ownerReason(value.reason)}.</strong></p>
          {value.note ? <p className="hm-rev__note">{value.note}</p> : null}
        </>
      ) : null}
      <p>{state === "refused" ? refusedText(part, value, event.status) : waitingText(part)}
        {value.earlierPublic ? ` Runners still see your earlier ${PART_WORD[part]}.` : ""}</p>
    </section>
  ));
}
