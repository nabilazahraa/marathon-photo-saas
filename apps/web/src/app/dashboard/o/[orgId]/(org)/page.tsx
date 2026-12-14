import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../../../components/format.ts";
import { Icon } from "../../../../../components/Icon.tsx";
import { LinkPending } from "../../../../../components/LinkPending.tsx";
import { OrgHeader } from "../../../../../components/OrgHeader.tsx";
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

const CURSOR = /^[0-9a-f-]{36}$/i;
const GALLERY_LABEL: Record<string, string> = { free: "Free", prepaid: "Prepaid", paid: "Paid" };

/** Dark or light text for a #RRGGBB brand colour, whichever has the higher contrast. */
function textOn(hex: string): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!m?.[1]) return "#fff";
  const channels = [0, 2, 4].map((i) => {
    const c = parseInt(m[1]!.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const [r = 0, g = 0, b = 0] = channels;
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  // Pick whichever of white (L = 1) or the dark theme text (L ~ 0.037) contrasts more.
  const onWhite = 1.05 / (luminance + 0.05);
  const onDark = (luminance + 0.05) / (0.037 + 0.05);
  return onDark > onWhite ? "#173d33" : "#fff";
}

function shortDate(iso: string | null, timeZone: string): string {
  if (!iso) return "Date not set";
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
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
    <>
      <OrgHeader
        org={org}
        title={title}
        actions={canManage ? <Link className="button" href={`${base}/events/new`}>+ New event</Link> : null}
      />
      <Flash params={query} />

      {none ? (
        <div className="empty-state compact">
          <span className="empty-icon"><Icon name="calendar" size={28} /></span>
          <h3>{cursor ? "No more events" : canManage ? "No events yet" : "No events are assigned to you yet"}</h3>
          <p>
            {cursor
              ? "You have reached the end of the list."
              : canManage
                ? "Create your first event. It stays a private draft until you publish it."
                : "An owner or admin of this organization needs to assign you to an event."}
          </p>
          {canManage && !cursor ? <Link className="button" href={`${base}/events/new`}>Create an event</Link> : null}
        </div>
      ) : (
        <>
          <ul className="tiles">
            <li>
              <span className="tile-label">Live events</span>
              <strong className="tile-value">{counts.published}</strong>
              <span className="tile-note">{counts.draft} {counts.draft === 1 ? "draft" : "drafts"} in progress</span>
            </li>
            <li>
              <span className="tile-label">Next event</span>
              <strong className="tile-value tile-value-text">{upcoming ? upcoming.name : "None scheduled"}</strong>
              <span className="tile-note">{upcoming ? shortDate(upcoming.startsAt, upcoming.timezoneName) : "Set a start date on a draft"}</span>
            </li>
            <li>
              <span className="tile-label">Archived</span>
              <strong className="tile-value">{counts.archived}</strong>
              <span className="tile-note">Galleries closed</span>
            </li>
            <li>
              <span className="tile-label">{wholeList ? "All events" : "On this page"}</span>
              <strong className="tile-value">{events.items.length}</strong>
              <span className="tile-note">{org.role === "photographer" ? "Assigned to you" : "In this workspace"}</span>
            </li>
          </ul>

          <div className="list-toolbar">
            <nav aria-label="Filter events by status">
              <ul className="segmented">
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
            <form className="list-search" action={base} method="get" role="search">
              {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
              {status ? <input type="hidden" name="status" value={status} /> : null}
              <label>
                <span className="visually-hidden">Search events</span>
                <input type="search" name="q" defaultValue={term ?? ""} placeholder="Search events" maxLength={100} />
              </label>
            </form>
          </div>

          {shown.length === 0 ? (
            <div className="empty-state compact">
              <h3>No matching events</h3>
              <p>
                Try another filter or search.{" "}
                <Link href={href({ status: null, q: null })}>Show all events<LinkPending /></Link>
              </p>
            </div>
          ) : (
            <div className="event-grid organizer-event-grid">
              {shown.map((event, index) => {
                const step = eventNextStep(event, canManage);
                const eventHref = `${base}/events/${event.id}`;
                const live = event.status === "published";
                return (
                  <article className={`event-card status-${event.status}`} key={event.id}>
                    <Link
                      className={`event-card-art art-variant-${index % 3}`}
                      href={eventHref}
                      prefetch={false}
                      tabIndex={-1}
                      aria-hidden="true"
                      style={event.brandPrimaryColor ? { background: event.brandPrimaryColor, color: textOn(event.brandPrimaryColor) } : undefined}
                    >
                      <div className="mini-track"><span /><span /><span /><span /></div>
                      <span className="event-art-label">{live ? "LIVE" : statusLabel(event.status).toUpperCase()}</span>
                      <span className="event-art-name">{event.name}</span>
                      <span className="event-art-arrow"><Icon name="arrow" size={22} /></span>
                      <LinkPending />
                    </Link>
                    <div className="event-card-body">
                      <div className="event-card-meta">
                        <span className={`badge ${statusTone(event.status)}`}>
                          {live ? <span className="status-dot" /> : null} {live ? "Live" : statusLabel(event.status)}
                        </span>
                        <span>{GALLERY_LABEL[event.galleryMode] ?? "Paid"} gallery</span>
                      </div>
                      <h3><Link href={eventHref} prefetch={false}>{event.name}<LinkPending /></Link></h3>
                      <p><Icon name="calendar" size={16} />{shortDate(event.startsAt, event.timezoneName)}</p>
                      {event.locationLabel ? <p><Icon name="pin" size={16} />{event.locationLabel}</p> : null}
                      <div className="event-organizer">
                        <Link className="next-step-link" href={step.path ? `${eventHref}/${step.path}` : eventHref} prefetch={false}>
                          {step.label}
                          <LinkPending />
                        </Link>
                        <Link href={eventHref} prefetch={false} tabIndex={-1} aria-hidden="true"><Icon name="arrow" size={18} /><LinkPending /></Link>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
      {cursor || events.nextCursor ? (
        <p className="pager">
          {cursor ? <Link className="button button-outline" href={base}>First page<LinkPending /></Link> : null}
          {events.nextCursor ? (
            <Link className="button button-outline" href={moreHref(events.nextCursor)}>More events<LinkPending /></Link>
          ) : null}
        </p>
      ) : null}
      {org.role === "photographer" ? (
        <p className="section-note">You see only the events you are assigned to.</p>
      ) : null}
    </>
  );
}
