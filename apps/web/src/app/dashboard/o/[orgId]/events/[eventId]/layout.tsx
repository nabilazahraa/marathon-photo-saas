import type { ReactNode } from "react";
import { Tabs } from "../../../../../../components/Tabs.tsx";
import { statusLabel } from "../../../../../../components/format.ts";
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
      <h1>
        {event.name} <span className="badge">{statusLabel(event.status)}</span>
      </h1>
      <Tabs
        label="Event"
        items={eventNav(org.role, `/dashboard/o/${org.id}/events/${event.id}`)}
      />
      {children}
    </>
  );
}
