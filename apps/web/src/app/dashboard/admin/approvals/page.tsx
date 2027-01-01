/* eslint-disable @next/next/no-img-element -- streamed by this site's own admin route, never cached. */
import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { formatDate } from "../../../../components/format.ts";
import { first } from "../../../../lib/admin-overview.ts";
import {
  approveLabel, checks, explain, kindLabel, PART_WORD, pickApproval, reasonsFor, sentAgo, waitingParts, type Approval,
} from "../../../../lib/approvals.ts";
import { eventInitials } from "../../../../lib/brand-color.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { approvalQueue } from "../../../../server/approvals.ts";
import { requireViewer } from "../../../../server/staff.ts";
import { AdminHead } from "../AdminParts.tsx";
import { approveEvent, rejectEvent } from "./actions.ts";
import "./approvals.css";

type Kind = "cover" | "logo";

function source(item: Approval, kind: Kind, current: boolean): string {
  const version = kind === "cover" ? (current ? item.currentCoverVersion : item.coverVersion) : current ? item.currentLogoVersion : item.logoVersion;
  // The version only makes the address new when the picture is; the route ignores it.
  return `/dashboard/admin/approvals/${item.eventId}/images/${kind}?${current ? "current=1&" : ""}v=${version}`;
}

const Initials = ({ name }: { name: string }) => <span className="hm-ap-ini" aria-hidden="true">{eventInitials(name)}</span>;

function Picture({ item, kind, current = false, caption }: { item: Approval; kind: Kind; current?: boolean; caption: string }) {
  const shown = !current || (kind === "cover" ? item.currentCoverVersion : item.currentLogoVersion) !== null;
  return (
    <figure className={`hm-ap-fig${current ? " hm-ap-fig--old" : ""}`}>
      {shown ? <img className={`hm-ap-img hm-ap-img--${kind}`} src={source(item, kind, current)} alt={`${caption} of ${item.name}`} /> : <Initials name={item.name} />}
      <figcaption>{caption}</figcaption>
    </figure>
  );
}

/**
 * P6-067, from the approved canvas "Fotosho approval screen": a first event, and every new banner
 * or logo, waits here. The queue's rows are links, so the page works without its script; the
 * reject form opens in place. Approve is the page's one lime button.
 */
export default async function ApprovalsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const items = await approvalQueue();
  const item = pickApproval(items, parseUuid(first(params.event)));
  const now = new Date();
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Approvals"
        lede="A company’s first event, and every new banner or logo, waits here before it shows on fotosho." />
      <Flash params={params} />
      {item === null ? (
        <section className="hm-ad-sec" aria-labelledby="hm-ap-none">
          <h2 id="hm-ap-none">Nothing to approve</h2>
          <p>You’re up to date. We’ll email you when an organizer sends a first event, a banner or a logo.</p>
        </section>
      ) : (
        <div className="hm-ap">
          <section className="hm-ad-sec hm-ap-queue" aria-labelledby="hm-ap-q">
            <div className="hm-ad-sec__head"><h2 id="hm-ap-q">Waiting</h2><span className="hm-ad-quiet">Oldest first</span></div>
            <ul>
              {items.map((row) => (
                <li key={row.eventId}>
                  <Link href={`/dashboard/admin/approvals?event=${row.eventId}`} prefetch={false} aria-current={row === item ? "true" : undefined}>
                    {row.coverVersion ? <img className="hm-ap-thumb" src={source(row, "cover", false)} alt="" />
                      : row.logoVersion ? <img className="hm-ap-thumb hm-ap-thumb--logo" src={source(row, "logo", false)} alt="" />
                        : <span className="hm-ap-thumb hm-ap-thumb--ini" aria-hidden="true">{eventInitials(row.name)}</span>}
                    <span className="hm-ap-row"><strong>{row.name}</strong><span>{kindLabel(row)}</span><span>{sentAgo(row.submittedAt, now)}</span></span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
          <Review item={item} />
        </div>
      )}
    </main>
  );
}

function Review({ item }: { item: Approval }) {
  const parts = waitingParts(item);
  const ids = (
    <>
      <input type="hidden" name="eventId" value={item.eventId} />
      {parts.map(({ part, version }) => <input key={part} type="hidden" name={`version-${part}`} value={version} />)}
    </>
  );
  const images = parts.flatMap(({ part }) => (part === "event" ? [] : [part]));
  const facts: [string, string][] = [
    ["Organization", item.organizationName],
    ["Owner", item.ownerEmail ?? "No active owner"],
    ["Race date", formatDate(item.startsAt, item.timezoneName)],
    ["City", item.locationLabel ?? "Not given"],
    ["Other published events", item.earlierEvents === 0 ? "None" : String(item.earlierEvents)],
  ];
  return (
    // The key closes the reject form when another event is picked.
    <section className="hm-ad-sec hm-ap-review" aria-labelledby="hm-ap-r" key={item.eventId}>
      <div className="hm-ap-title">
        <p>{kindLabel(item)}</p>
        <h2 id="hm-ap-r">{item.name}</h2>
        <p className="hm-ap-what">{explain(item)}</p>
      </div>
      {images.length ? images.map((kind) => (
        <div className="hm-ap-pics" key={kind}>
          <Picture item={item} kind={kind} caption={`New ${PART_WORD[kind]}`} />
          {item.listingVersion ? null : <Picture item={item} kind={kind} current caption="On the site now" />}
        </div>
      )) : (
        <figure className="hm-ap-fig"><Initials name={item.name} /><figcaption>How it would look on the home page</figcaption></figure>
      )}
      <div className="hm-ap-acts">
        <form action={approveEvent}>{ids}<button type="submit" className="hm-btn hm-btn--primary">{approveLabel(item)}</button></form>
        <details className="hm-ap-reject">
          <summary>Reject…</summary>
          <form action={rejectEvent}>
            {ids}
            {parts.map(({ part }) => (
              <fieldset key={part}>
                <legend>{parts.length > 1 ? `Reject the ${PART_WORD[part]}: why?` : "Why are you rejecting it?"}</legend>
                <div className="hm-ap-reasons">
                  {reasonsFor(part).map(([code, label]) => (
                    <label key={code}><input type="radio" name="refusal" value={`${part}:${code}`} required /><span>{label}</span></label>
                  ))}
                </div>
              </fieldset>
            ))}
            <label className="hm-ad-field"><span>Note to the owner (optional)</span>
              <textarea name="note" rows={2} maxLength={500} placeholder="What should they change?" /></label>
            <div><button type="submit" className="hm-btn hm-ap-danger">Reject and email the owner</button></div>
          </form>
        </details>
        <Link className="hm-link hm-ap-open" href={`/events/${item.eventId}`}>Open the event page</Link>
      </div>
      <div className="hm-ap-facts">
        <dl>{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        <div className="hm-ad-side">
          <h3>Check before you approve</h3>
          <ul>{checks(item).map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      </div>
    </section>
  );
}
