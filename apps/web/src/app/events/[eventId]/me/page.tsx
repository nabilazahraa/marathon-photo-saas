import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { Icon } from "../../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../../components/PublicChrome.tsx";
import { parseUuid } from "../../../../lib/ids.ts";
import { currentParticipant } from "../../../../server/participant.ts";
import { signOut } from "../sign-in/actions.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photos · Marathon Photo" };

/** Signed-in landing page. P4-002 replaces the placeholder section with the bib gallery. */
export default async function ParticipantHomePage({ params }: { params: Promise<{ eventId: string }> }) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  const participant = await currentParticipant(eventId);
  if (!participant) redirect(`/events/${eventId}/sign-in`);
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail" id="main-content">
        <Link className="breadcrumb" href={`/events/${eventId}`}>← Event</Link>
        <section className="gallery-notice" aria-labelledby="participant-title">
          <span className="empty-icon"><Icon name="camera" size={26} /></span>
          <div>
            <h1 id="participant-title">Signed in as bib {participant.bibNumber}</h1>
            <p>Your photos will appear here once the gallery opens.</p>
          </div>
        </section>
        <form action={signOut.bind(null, eventId)} style={{ marginTop: 14 }}>
          <button type="submit" className="button-secondary">Sign out</button>
        </form>
      </main>
      <PublicFooter />
    </>
  );
}
