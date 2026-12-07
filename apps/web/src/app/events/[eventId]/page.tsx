import Link from "next/link";
import { notFound } from "next/navigation";
import { ApiError } from "../../../lib/api-client.ts";
import { parseUuid } from "../../../lib/ids.ts";
import type { PublicEvent } from "../../../lib/types.ts";
import { formatDateTime } from "../../../components/format.ts";
import { Icon } from "../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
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
      <PublicHeader />
      <main className="directory-main event-detail" id="main-content">
        <Link className="breadcrumb" href="/#events">← All events</Link>
        <section className="event-detail-hero" aria-labelledby="event-title">
          <div className="mini-track" aria-hidden="true"><span /><span /><span /><span /></div>
          <div>
            <p className="eyebrow"><span className="status-dot" /> {event.galleryMode === "free" ? "FREE GALLERY" : "PAID GALLERY"}</p>
            <h1 id="event-title">{event.name}</h1>
            <p>Organized by {event.organizerName}</p>
          </div>
          <div className="event-facts">
            <div className="event-fact">
              <Icon name="calendar" size={18} />
              <div><span>Date and time</span><p>{formatDateTime(event.startsAt, event.timezoneName)} ({event.timezoneName})</p></div>
            </div>
            {event.locationLabel ? (
              <div className="event-fact">
                <Icon name="pin" size={18} />
                <div><span>Location</span><p>{event.locationLabel}</p></div>
              </div>
            ) : null}
          </div>
        </section>
        <section className="gallery-notice" aria-labelledby="gallery-title">
          <span className="empty-icon"><Icon name="camera" size={26} /></span>
          <div>
            <h2 id="gallery-title">Photos are not open to runners yet</h2>
            <p>Participant galleries open in a later release. Check back after race day.</p>
          </div>
        </section>
      </main>
      <PublicFooter />
    </>
  );
}
