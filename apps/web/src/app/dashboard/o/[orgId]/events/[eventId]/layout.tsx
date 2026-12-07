import Link from "next/link";
import type { ReactNode } from "react";
import { Tabs } from "../../../../../../components/Tabs.tsx";
import { statusLabel, statusTone } from "../../../../../../components/format.ts";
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
          <li><Link href={`/dashboard/o/${org.id}`}>{org.name}</Link></li>
          <li><Link href={`/dashboard/o/${org.id}`}>{org.role === "photographer" ? "Assigned events" : "Events"}</Link></li>
          <li aria-current="page">{event.name}</li>
        </ol>
      </nav>
      <div className="page-head">
        <h1>
          {event.name} <span className={`badge ${statusTone(event.status)}`}>{statusLabel(event.status)}</span>
        </h1>
      </div>
      <Tabs
        label="Event"
        items={eventNav(org.role, `/dashboard/o/${org.id}/events/${event.id}`)}
      />
      {children}
    </>
  );
}
