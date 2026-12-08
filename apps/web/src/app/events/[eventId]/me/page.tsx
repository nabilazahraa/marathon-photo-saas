import Link from "next/link";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { Icon } from "../../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../../components/PublicChrome.tsx";
import { parseUuid } from "../../../../lib/ids.ts";
import { participantCookiePolicy } from "../../../../lib/participant-auth.ts";
import { galleryCursor, galleryLinks, loadGallery } from "../../../../lib/participant-gallery.ts";
import { currentParticipant, participantApi } from "../../../../server/participant.ts";
import { faceSearchAvailable } from "../../../../server/participant-face.ts";
import { signOut } from "../sign-in/actions.ts";
import styles from "./gallery.module.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photos · Marathon Photo" };

/** The signed-in runner's photos (P4-002): watermarked previews of their approved matches. */
export default async function ParticipantGalleryPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  const participant = await currentParticipant(eventId);
  if (!participant) redirect(`/events/${eventId}/sign-in`);
  const api = await participantApi();
  if (!api) redirect(`/events/${eventId}/sign-in?error=unavailable`);
  const query = await searchParams;
  const cursor = galleryCursor(Array.isArray(query.cursor) ? query.cursor[0] : query.cursor);
  const session = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
  const [page, faceSearch] = await Promise.all([loadGallery(api, session, cursor), faceSearchAvailable(api, session)]);
  // The session ended between the two calls (sign-out, event unpublished, expiry).
  if (!page) redirect(`/events/${eventId}/sign-in`);
  const base = `/events/${eventId}/me`;
  const links = galleryLinks(eventId, faceSearch);
  const countText = `${page.totalCount} ${page.totalCount === 1 ? "photo" : "photos"}`;

  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail" id="main-content">
        <Link className="breadcrumb" href={`/events/${eventId}`}>← Event</Link>
        <div className={styles.summary}>
          <h1 id="gallery-title">Your photos, bib {participant.bibNumber}</h1>
          <p className={styles.count} role="status">Gallery live · {countText}</p>
        </div>
        {links.length > 0 ? (
          <nav className={styles.links} aria-label="Your pages">
            {links.map((link) => (
              <Link key={link.href} className="button-secondary" href={link.href}>{link.label}</Link>
            ))}
          </nav>
        ) : null}
        {page.items.length > 0 ? (
          <>
            <ul className={styles.grid} aria-labelledby="gallery-title">
              {page.items.map((photo, index) => (
                <li key={photo.photoId}>
                  <a className={styles.tile} href={photo.previewUrl} target="_blank" rel="noopener noreferrer">
                    {/* Short-lived signed links: no image optimizer. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={photo.thumbnailUrl}
                      alt={`Race photo ${index + 1} of ${page.items.length} on this page. Opens the watermarked preview.`}
                      loading="lazy"
                      decoding="async"
                      referrerPolicy="no-referrer"
                    />
                  </a>
                </li>
              ))}
            </ul>
            <p className={styles.note}>
              Previews are watermarked. Links expire after a few minutes; reload the page if one stops working.
            </p>
            <nav className={styles.pager} aria-label="Gallery pages">
              {cursor ? <Link className="button-secondary" href={base}>First page</Link> : null}
              {page.nextCursor ? (
                <Link className="button-primary" href={`${base}?cursor=${encodeURIComponent(page.nextCursor)}`}>
                  More photos <Icon name="arrow" size={17} />
                </Link>
              ) : null}
            </nav>
          </>
        ) : (
          <section className="gallery-notice" aria-labelledby="empty-title">
            <span className="empty-icon"><Icon name="camera" size={26} /></span>
            <div>
              <h2 id="empty-title">{cursor ? "No more photos" : "No photos found yet"}</h2>
              <p>
                {cursor
                  ? "You have reached the end of your photos."
                  : "Photos appear here once the organizer has matched and published them. Check back later."}
              </p>
              <p>
                Think a photo of you is missing? <Link href="/contact">Contact support</Link> with your event and bib number.
              </p>
              {cursor ? <p><Link href={base}>Back to the first page</Link></p> : null}
            </div>
          </section>
        )}
        <form action={signOut.bind(null, eventId)} style={{ marginTop: 14 }}>
          <button type="submit" className="button-secondary">Sign out</button>
        </form>
      </main>
      <PublicFooter />
    </>
  );
}
