import Link from "next/link";
import type { ReactNode } from "react";
import { EventHead } from "../../../../../../components/EventHead.tsx";
import { LinkPending } from "../../../../../../components/LinkPending.tsx";
import { PageTitle } from "../../../../../../components/PageTitle.tsx";
import { Sidebar } from "../../../../../../components/Sidebar.tsx";
import { statusLabel } from "../../../../../../components/format.ts";
import { SettingsTabs } from "../../../../../../components/SettingsTabs.tsx";
import { eventNavGroups, eventSettingsTabs } from "../../../../../../lib/roles.ts";
import { requireEvent } from "../../../../../../server/staff.ts";

function shortDate(iso: string | null, timeZone: string): string {
  if (!iso) return "Date not set";
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

/**
 * P6-008: every event page shares the event sidebar (event card plus grouped navigation).
 * P6-019 (round 15 board): the card puts the status, the name, the date and the place on their
 * own lines, without the logo. P6-020 (round 16): the overview draws its own head.
 */
export default async function EventLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ orgId: string; eventId: string }>;
}) {
  const { orgId, eventId } = await params;
  const { org, event } = await requireEvent(orgId, eventId);
  const orgBase = `/dashboard/o/${org.id}`;
  const groups = eventNavGroups(org.role, `${orgBase}/events/${event.id}`);
  const eventsLabel = org.role === "photographer" ? "Your events" : "Events";
  const card = (
    <div className="sidebar-top">
      <Link className="sidebar-back" href={orgBase} prefetch={false}>
        <svg className="sidebar-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5" /></svg>
        All {eventsLabel.toLowerCase()}
        <LinkPending />
      </Link>
      <div className={`sidebar-event status-${event.status}`}>
        <span className="sidebar-event-status">{statusLabel(event.status === "published" ? "live" : event.status)}</span>
        <strong>{event.name}</strong>
        <span>{shortDate(event.startsAt, event.timezoneName)}</span>
        {event.locationLabel ? <span>{event.locationLabel}</span> : null}
      </div>
    </div>
  );
  return (
    <>
      <Sidebar label="Event" top={card} groups={groups} />
      <main id="main-content" className="app-main">
        {/* P6-020: the overview draws its own head (round 16), so this one is left out there. */}
        <EventHead overviewHref={`${orgBase}/events/${event.id}`}>
          <div className="main-head main-head--event">
            <div>
              <nav aria-label="Breadcrumb">
                <ol className="main-crumb crumbs">
                  <li>{org.name}</li>
                  <li><Link href={orgBase} prefetch={false}>{eventsLabel}<LinkPending /></Link></li>
                  <li aria-current="page">{event.name}</li>
                </ol>
              </nav>
              <PageTitle items={groups.flatMap((group) => group.items)} fallback={event.name} />
            </div>
          </div>
          <SettingsTabs items={eventSettingsTabs(org.role, `${orgBase}/events/${event.id}`)} />
        </EventHead>
        {children}
      </main>
    </>
  );
}
