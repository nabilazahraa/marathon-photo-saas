import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../components/format.ts";
import { LinkPending } from "../../../../../components/LinkPending.tsx";
import {
  EVENT_FILTERS,
  EVENT_FILTER_LABEL,
  countByStatus,
  eventFilter,
  eventNextStep,
  filterEvents,
  nextUpcoming,
  searchTerm,
  type EventFilter,
} from "../../../../../lib/organizer-dashboard.ts";
import { roleAllows } from "../../../../../lib/roles.ts";
import type { OrganizerEvent, Page } from "../../../../../lib/types.ts";
import { load, requireOrg } from "../../../../../server/staff.ts";
import "./events.css";

const CURSOR = /^[0-9a-f-]{36}$/i;
const GALLERY_LABEL: Record<string, string> = { free: "Free", prepaid: "Prepaid", paid: "Paid" };

function shortDate(iso: string | null, timeZone: string): string {
  if (!iso) return "Date not set";
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

/** The status chip: lime Live, outlined Draft, grey Archived (round 13 board). */
function StatusChip({ status }: { status: string }) {
  const tone = status === "published" ? "live" : status === "draft" ? "draft" : "archived";
  return <span className={`hm-ev-status hm-ev-status--${tone}`}>{status === "published" ? "Live" : statusLabel(status)}</span>;
}

function PlusIcon() {
  return (
    <svg className="hm-ev-ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M10 4v12M4 10h12" /></svg>
  );
}

/** One event as a board row: cover, name and place, date, gallery, status and the next step. */
function EventRow({ event, base, canManage }: { event: OrganizerEvent; base: string; canManage: boolean }) {
  const step = eventNextStep(event, canManage);
  const eventHref = `${base}/events/${event.id}`;
  const gallery = `${GALLERY_LABEL[event.galleryMode] ?? "Paid"}`;
  // A published event's next step is opening it; the status chip already says it is live.
  const stepLabel = event.status === "published" ? "Open the event" : step.label;
  const tone = event.status === "published" ? "live" : event.status === "draft" ? "draft" : "archived";
  return (
    <tr className={`hm-ev-row hm-ev-row--${tone}`}>
      <td className="hm-ev-row__event">
        <div>
          {event.hasCover ? (
            <span className="hm-photo hm-ev-row__cover">
              {/* The staff proxy authorises each request and streams the full image, so only covers near the screen load. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`${eventHref}/branding/cover`} alt="" loading="lazy" decoding="async" />
            </span>
          ) : (
            <span className="hm-ev-row__cover hm-ev-row__cover--none">No cover</span>
          )}
          <span className="hm-ev-row__name">
            <Link href={eventHref} prefetch={false}>{event.name}<LinkPending /></Link>
            {event.locationLabel ? <span className="hm-ev-row__loc">{event.locationLabel}</span> : null}
          </span>
        </div>
      </td>
      <td className="hm-ev-row__date">
        <span className={event.startsAt ? undefined : "hm-ev-row__unset"}>{shortDate(event.startsAt, event.timezoneName)}</span>
        <span className="hm-ev-row__gal">{gallery} gallery</span>
      </td>
      <td className="hm-ev-row__gallery">{gallery}</td>
      <td><StatusChip status={event.status} /></td>
      <td className="hm-ev-row__next">
        {event.status === "archived" ? (
          <span className="hm-ev-row__unset">{step.label}</span>
        ) : (
          <Link className="hm-link" href={step.path ? `${eventHref}/${step.path}` : eventHref} prefetch={false}>
            {stepLabel}<span className="visually-hidden">: {event.name}</span>
            <LinkPending />
          </Link>
        )}
      </td>
    </tr>
  );
}

export default async function EventsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId);
  const query = await searchParams;
  const cursor = typeof query.cursor === "string" && CURSOR.test(query.cursor) ? query.cursor : undefined;
  const status = eventFilter(query.status);
  const term = searchTerm(query.q);
  // The API returns up to 100 events a page; counts, tabs and search cover the page shown.
  const events = await load(
    client.get<Page<OrganizerEvent>>("/v1/organizer/events", { organizationId: org.id, cursor }),
  );
  const canManage = roleAllows(org.role, "manage");
  const base = `/dashboard/o/${org.id}`;
  const counts = countByStatus(events.items);
  const shown = filterEvents(events.items, status, term);
  const upcoming = nextUpcoming(events.items, new Date());
  const wholeList = !cursor && !events.nextCursor;
  const title = org.role === "photographer" ? "Assigned events" : "Events";
  const href = (next: { status?: EventFilter | null; q?: string | null }) => {
    const params = new URLSearchParams();
    if (cursor) params.set("cursor", cursor);
    const s = next.status === undefined ? status : next.status;
    const q = next.q === undefined ? term : next.q;
    if (s) params.set("status", s);
    if (q) params.set("q", q);
    const text = params.toString();
    return text ? `${base}?${text}` : base;
  };
  // The next page keeps the status filter and search.
  const moreHref = (next: string) => {
    const params = new URLSearchParams({ cursor: next });
    if (status) params.set("status", status);
    if (term) params.set("q", term);
    return `${base}?${params.toString()}`;
  };
  const none = events.items.length === 0;

  return (
    <div className="hm hm-ev">
      <div className="hm-ev__head">
        <div>
          <p className="hm-ev__crumb">{org.name}</p>
          <h1>{title}</h1>
        </div>
        {canManage ? (
          <Link className={`hm-btn hm-btn--small ${none && !cursor ? "hm-btn--secondary" : "hm-btn--primary"} hm-ev__new`} href={`${base}/events/new`}>
            <PlusIcon />New event
          </Link>
        ) : null}
      </div>
      <Flash params={query} />

      {none ? (
        <div className="hm-ev-empty">
          <h2>{cursor ? "No more events" : canManage ? "No events yet" : "No events are assigned to you yet"}</h2>
          <p>
            {cursor
              ? "You have reached the end of the list."
              : canManage
                ? "Create your first event. It stays a private draft until you publish it."
                : "An owner or admin of this organization needs to assign you to an event."}
          </p>
          {canManage && !cursor ? <Link className="hm-btn hm-btn--primary hm-btn--small" href={`${base}/events/new`}>Create an event</Link> : null}
        </div>
      ) : (
        <>
          <dl className="hm-ev-stats">
            <div>
              <dt>Live events</dt>
              <dd className="hm-ev-stats__fig">{counts.published}</dd>
              <dd className="hm-ev-stats__note">{counts.draft} {counts.draft === 1 ? "draft" : "drafts"} in progress</dd>
            </div>
            <div>
              <dt>Next event</dt>
              <dd className="hm-ev-stats__fig hm-ev-stats__fig--text">{upcoming ? upcoming.name : "None scheduled"}</dd>
              <dd className="hm-ev-stats__note">{upcoming ? shortDate(upcoming.startsAt, upcoming.timezoneName) : "Set a start date on a draft"}</dd>
            </div>
            <div>
              <dt>Archived</dt>
              <dd className="hm-ev-stats__fig">{counts.archived}</dd>
              <dd className="hm-ev-stats__note">Galleries closed</dd>
            </div>
            <div>
              <dt>{wholeList ? "All events" : "On this page"}</dt>
              <dd className="hm-ev-stats__fig">{events.items.length}</dd>
              <dd className="hm-ev-stats__note">{org.role === "photographer" ? "Assigned to you" : "In this workspace"}</dd>
            </div>
          </dl>

          <div className="hm-ev-toolbar">
            <nav aria-label="Filter events by status">
              <ul className="hm-ev-tabs">
                <li>
                  <Link href={href({ status: null })} aria-current={status === null ? "page" : undefined}>
                    All <span>{events.items.length}</span>
                    <LinkPending />
                  </Link>
                </li>
                {EVENT_FILTERS.map((filter) => (
                  <li key={filter}>
                    <Link href={href({ status: filter })} aria-current={status === filter ? "page" : undefined}>
                      {EVENT_FILTER_LABEL[filter]} <span>{counts[filter]}</span>
                      <LinkPending />
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            <form className="hm-ev-find" action={base} method="get" role="search">
              {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
              {status ? <input type="hidden" name="status" value={status} /> : null}
              <label>
                <span className="visually-hidden">Search events</span>
                <svg className="hm-ev-ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="9" cy="9" r="5.5" /><path d="m13 13 4 4" /></svg>
                <input type="search" name="q" defaultValue={term ?? ""} placeholder="Search events" maxLength={100} />
              </label>
            </form>
          </div>

          {shown.length === 0 ? (
            <div className="hm-state">
              <h2>No matching events</h2>
              <p>Try another filter or search.</p>
              <Link className="hm-link" href={href({ status: null, q: null })}>Show all events<LinkPending /></Link>
            </div>
          ) : (
            <table className="hm-ev-board">
              <caption className="visually-hidden">{title} in {org.name}</caption>
              <thead>
                <tr><th scope="col">Event</th><th scope="col">Date</th><th scope="col">Gallery</th><th scope="col">Status</th><th scope="col">Next step</th></tr>
              </thead>
              <tbody>
                {shown.map((event) => <EventRow key={event.id} event={event} base={base} canManage={canManage} />)}
              </tbody>
            </table>
          )}
        </>
      )}
      {cursor || events.nextCursor ? (
        <p className="hm-ev-pager">
          {cursor ? <Link className="hm-btn hm-btn--secondary hm-btn--small" href={base}>First page<LinkPending /></Link> : null}
          {events.nextCursor ? (
            <Link className="hm-btn hm-btn--secondary hm-btn--small" href={moreHref(events.nextCursor)}>More events<LinkPending /></Link>
          ) : null}
        </p>
      ) : null}
      {org.role === "photographer" ? (
        <p className="hm-ev-note">You see only the events you are assigned to.</p>
      ) : null}
    </div>
  );
}
