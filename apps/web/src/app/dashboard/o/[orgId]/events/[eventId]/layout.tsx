import Link from "next/link";
import type { ReactNode } from "react";
import { Tabs } from "../../../../../../components/Tabs.tsx";
import { formatDateTime, statusLabel, statusTone } from "../../../../../../components/format.ts";
import { Icon } from "../../../../../../components/Icon.tsx";
import { eventNav } from "../../../../../../lib/roles.ts";
import { requireEvent } from "../../../../../../server/staff.ts";

export default async function EventLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ orgId: string; eventId: string }>;
}) {
  const { orgId, eventId } = await params;
  const { org, event } = await requireEvent(orgId, eventId);
  return (
    <>
      <nav aria-label="Breadcrumb">
        <ol className="crumbs">
          <li>{org.name}</li>
          <li><Link href={`/dashboard/o/${org.id}`}>{org.role === "photographer" ? "Assigned events" : "Events"}</Link></li>
          <li aria-current="page">{event.name}</li>
        </ol>
      </nav>
      <header className="event-band">
        <div className="mini-track" aria-hidden="true"><span /><span /><span /><span /></div>
        <div className="event-band-copy">
          <span className={`badge ${statusTone(event.status)}`}>{statusLabel(event.status)}</span>
          <h1>{event.name}</h1>
          <p>
            <span><Icon name="calendar" size={16} /> {formatDateTime(event.startsAt, event.timezoneName)}</span>
            {event.locationLabel ? <span><Icon name="pin" size={16} /> {event.locationLabel}</span> : null}
          </p>
        </div>
        {event.hasLogo ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className="event-band-logo" src={`/dashboard/o/${org.id}/events/${event.id}/branding/logo`} alt="" />
        ) : null}
      </header>
      <Tabs
        label="Event"
        items={eventNav(org.role, `/dashboard/o/${org.id}/events/${event.id}`)}
      />
      {children}
    </>
  );
}
