import Link from "next/link";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { Icon } from "../../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../../components/PublicChrome.tsx";
import { galleryShop } from "../../../../lib/gallery-shop.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { newOrderId, readOrderFlash, type EntitlementList, type OrderList } from "../../../../lib/orders.ts";
import { participantCookiePolicy } from "../../../../lib/participant-auth.ts";
import { galleryCursor, galleryLinks, loadGallery } from "../../../../lib/participant-gallery.ts";
import { currentParticipant, participantApi } from "../../../../server/participant.ts";
import { faceSearchAvailable } from "../../../../server/participant-face.ts";
import { participantOrdersClient } from "../../../../server/participant-orders.ts";
import { buyNow, buyPackage, downloadPhoto, hidePhoto, startCheckout } from "../../../participant/orders/actions.ts";
import { signOut } from "../sign-in/actions.ts";
import { GallerySignOut, GalleryShopView } from "./GalleryShopView.tsx";
import styles from "./gallery.module.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photos · Marathon Photo" };

/**
 * P5-011: what the runner can buy and already owns, for the tick boxes and Download buttons.
 * Null when the orders service does not answer: the gallery then shows previews only.
 */
async function loadOffer(): Promise<{ list: OrderList; entitlements: EntitlementList | null } | null> {
  try {
    const orders = await participantOrdersClient();
    if (!orders) return null;
    const list = await orders.list();
    return { list, entitlements: await orders.entitlements().catch(() => null) };
  } catch {
    return null;
  }
}

/** The signed-in runner's photos (P4-002): watermarked previews of their approved matches,
 * and (P5-011) the place to buy and download them. */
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
  const [page, faceSearch, offer] = await Promise.all([
    loadGallery(api, session, cursor),
    faceSearchAvailable(api, session),
    loadOffer(),
  ]);
  // The session ended between the two calls (sign-out, event unpublished, expiry).
  if (!page) redirect(`/events/${eventId}/sign-in`);
  const base = `/events/${eventId}/me`;
  const links = galleryLinks(eventId, faceSearch);
  const countText = `${page.totalCount} ${page.totalCount === 1 ? "photo" : "photos"}`;
  const shop = galleryShop(offer?.list, offer?.entitlements, page.totalCount);
  const flash = readOrderFlash(query);
  const orderId = newOrderId();
  const storageKey = `marathon-photo:selection:${eventId}:${participant.bibNumber}`;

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
        {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
        {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
        {page.items.length > 0 ? (
          <>
            <GalleryShopView
              // Every server render starts the view afresh (a new gallery page, or the result of
              // a buy attempt, after which the browser has reset the form). Ticks are restored
              // from this tab's storage, so paging keeps them.
              key={orderId}
              photos={page.items.map(({ photoId, previewUrl, thumbnailUrl, foundByFace }) => ({ photoId, previewUrl, thumbnailUrl, foundByFace }))}
              shop={shop}
              eventId={eventId}
              morePages={cursor !== undefined || page.nextCursor !== null}
              storageKey={storageKey}
              newOrderId={orderId}
              packageOrderId={newOrderId()}
              buyNow={buyNow}
              startCheckout={startCheckout}
              getFreeAccess={buyPackage}
              downloadPhoto={downloadPhoto}
              hidePhoto={hidePhoto}
              classes={styles}
            />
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
        <GallerySignOut action={signOut.bind(null, eventId)} storageKey={storageKey} />
      </main>
      <PublicFooter />
    </>
  );
}
