import Link from "next/link";
import { notFound } from "next/navigation";
import { ApiError } from "../../../lib/api-client.ts";
import { parseUuid } from "../../../lib/ids.ts";
import type { PublicEvent } from "../../../lib/types.ts";
import { formatDateTime } from "../../../components/format.ts";
import { publicClient } from "../../../server/public-api.ts";

export const dynamic = "force-dynamic";

export default async function PublicEventPage({ params }: { params: Promise<{ eventId: string }> }) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  let event: PublicEvent;
  try {
    event = await publicClient().get<PublicEvent>(`/v1/events/${eventId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
  return (
    <>
      <header className="topbar">
        <Link className="brand" href="/">Marathon Photo</Link>
      </header>
      <main>
        <p><Link href="/">← All events</Link></p>
        <h1>{event.name}</h1>
        <p>{formatDateTime(event.startsAt, event.timezoneName)} ({event.timezoneName})</p>
        {event.locationLabel ? <p>{event.locationLabel}</p> : null}
        <p>Organized by {event.organizerName}</p>
        <p className="muted">
          {event.galleryMode === "free" ? "Free gallery" : "Paid gallery"}. Participant galleries
          open in a later release.
        </p>
      </main>
    </>
  );
}
