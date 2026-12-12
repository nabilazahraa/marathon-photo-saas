import Link from "next/link";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../components/Flash.tsx";
import { ApiError } from "../../../lib/api-client.ts";
import { readFaceFlash } from "../../../lib/face.ts";
import { galleryShop } from "../../../lib/gallery-shop.ts";
import { parseUuid } from "../../../lib/ids.ts";
import { newOrderId, readOrderFlash, type EntitlementList, type OrderList } from "../../../lib/orders.ts";
import {
  participantCookiePolicy,
  unpackChallenge,
  type ParticipantApi,
  type ParticipantContext,
} from "../../../lib/participant-auth.ts";
import { galleryCursor, loadGallery } from "../../../lib/participant-gallery.ts";
import type { PublicEvent } from "../../../lib/types.ts";
import { formatDateTime } from "../../../components/format.ts";
import { Icon } from "../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { galleryModeLabel } from "../../../lib/gallery-mode-label.ts";
import { currentParticipant, participantApi } from "../../../server/participant.ts";
import { faceState } from "../../../server/participant-face.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { publicClient } from "../../../server/public-api.ts";
import { buyNow, buyPackage, checkCoupon, downloadPhoto, hidePhoto, startCheckout } from "../../participant/orders/actions.ts";
import { SelfiePanel } from "./me/face/SelfiePanel.tsx";
import { GallerySignOut, GalleryShopView } from "./me/GalleryShopView.tsx";
import styles from "./me/gallery.module.css";
import { requestCode, signOut, verifyCode } from "./sign-in/actions.ts";

export const dynamic = "force-dynamic";

/** The selfie panel opens by default below this many photos (P4-010). */
const FEW_PHOTOS = 5;

// Fixed messages only; nothing from the API response or the form is echoed back.
const ERRORS: Record<string, string> = {
  invalid: "Enter the email address you registered with.",
  rate_limited: "Too many attempts. Wait a few minutes and try again.",
  unavailable: "Sign-in is not available right now. Try again later.",
  expired: "That code request has ended. Ask for a new code.",
  refused: "That code did not work. Check it and try again, or ask for a new code.",
};
const NOTICES: Record<string, string> = { signed_out: "You have signed out." };
const ERROR_ID = "sign-in-error";
/** Marks a field invalid and points it at the error message when that error is about it. */
function fieldError(active: boolean) {
  return active ? { "aria-invalid": true, "aria-describedby": ERROR_ID } : {};
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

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

/**
 * The event page, and (P4-010, owner decision 11 December 2026) the one page on which a
 * runner finds their photos: the email, then the emailed code, then their gallery with the
 * optional selfie search, all at this address.
 */
export default async function PublicEventPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  let event: PublicEvent;
  try {
    event = await publicClient().get<PublicEvent>(`/v1/events/${eventId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
  const query = await searchParams;
  const participant = await currentParticipant(eventId);
  const api = participant ? await participantApi() : null;
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail" id="main-content">
        <Link className="breadcrumb" href="/#events">← All events</Link>
        <section className="event-detail-hero" aria-labelledby="event-title">
          <div className="mini-track" aria-hidden="true"><span /><span /><span /><span /></div>
          <div>
            <p className="eyebrow"><span className="status-dot" /> {galleryModeLabel(event.galleryMode).toUpperCase()}</p>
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
        {/* Only published events are public, and a published event's gallery is open
            (owner decision 7 Dec 2026, P4-002); unpublished events are not found. */}
        {participant && api ? (
          <RunnerGallery eventId={eventId} participant={participant} api={api} query={query} />
        ) : (
          <FindPhotos eventId={eventId} query={query} />
        )}
      </main>
      <PublicFooter />
    </>
  );
}

/** Not signed in: the email, then the code, in the same card. */
async function FindPhotos({ eventId, query }: { eventId: string; query: Awaited<SearchParams> }) {
  const hasChallenge =
    unpackChallenge((await cookies()).get(participantCookiePolicy().challengeName)?.value, eventId) !== null;
  const codeStep = first(query.step) === "code" && hasChallenge;
  const errorKey = first(query.error) ?? "";
  // Own keys only: a URL value such as "constructor" must not match an inherited property.
  const error = Object.hasOwn(ERRORS, errorKey) ? ERRORS[errorKey] : undefined;
  const noticeKey = first(query.notice) ?? "";
  const notice = Object.hasOwn(NOTICES, noticeKey) ? NOTICES[noticeKey] : undefined;
  return (
    <div className="find-photos">
      <section className="find-card" aria-labelledby="find-title">
        <p className="eyebrow" role="status"><span className="status-dot" /> GALLERY LIVE</p>
        <h2 id="find-title">Find your race photos</h2>
        {notice ? <p className="flash notice" role="status">{notice}</p> : null}
        {error ? <p className="flash error" role="alert" id={ERROR_ID}>{error}</p> : null}
        {codeStep ? (
          <>
            <p>
              If that email is on the event&rsquo;s roster, we have emailed it a 6-digit code. It expires in
              10 minutes and works once.
            </p>
            <form action={verifyCode.bind(null, eventId)}>
              <label>
                Sign-in code
                <input
                  name="code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  pattern="[0-9 \-]{6,9}"
                  maxLength={9}
                  required
                  autoFocus
                  {...fieldError(errorKey === "refused")}
                />
              </label>
              <button type="submit" className="button-primary">
                Show my photos <Icon name="arrow" size={17} />
              </button>
            </form>
            <p className="muted">
              No email? Check spam, or <Link href={`/events/${eventId}`}>use a different email or ask for a new code</Link>.
              A new code replaces the old one.
            </p>
          </>
        ) : (
          <>
            <p>Enter the email address you registered with. We email you a one-time code.</p>
            <form action={requestCode.bind(null, eventId)}>
              <label>
                Email you registered with
                <input
                  name="email"
                  type="email"
                  autoComplete="email"
                  maxLength={320}
                  required
                  {...fieldError(errorKey === "invalid")}
                />
              </label>
              <button type="submit" className="button-primary">
                Email me a code <Icon name="arrow" size={17} />
              </button>
            </form>
          </>
        )}
      </section>
      <aside className="find-aside">
        <section className="find-benefits" aria-labelledby="benefits-title">
          <h2 id="benefits-title">What you get</h2>
          <ul>
            <li>Every matched photo of you</li>
            <li>Watermarked previews</li>
            <li>Full-quality downloads</li>
          </ul>
        </section>
        <p className="find-terms muted">
          By signing in you agree to the <Link href="/terms">terms</Link>; see how we handle your data in the{" "}
          <Link href="/privacy">privacy policy</Link>.
        </p>
      </aside>
    </div>
  );
}

/** Signed in: the runner's photos (P4-002), buying (P5-011) and selfie search, in place. */
async function RunnerGallery({
  eventId,
  participant,
  api,
  query,
}: {
  eventId: string;
  participant: ParticipantContext;
  api: ParticipantApi;
  query: Awaited<SearchParams>;
}) {
  const cursor = galleryCursor(first(query.cursor));
  const session = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
  const [page, face, offer] = await Promise.all([
    loadGallery(api, session, cursor),
    faceState(api, session),
    loadOffer(),
  ]);
  const storageKey = `marathon-photo:selection:${eventId}:${participant.bibNumber}`;
  // Per runner, like the selection, so the next runner on a shared tab starts afresh.
  const panelKey = `marathon-photo:selfie-panel:${eventId}:${participant.bibNumber}`;
  const strip = (
    <div className="signed-in-strip">
      <p><span aria-hidden="true">✓</span> Signed in · Bib {participant.bibNumber}</p>
      <div>
        <Link className="button-secondary" href="/participant/orders">Your orders</Link>
        <GallerySignOut action={signOut.bind(null, eventId)} storageKey={storageKey} />
      </div>
    </div>
  );
  // The session ended between the two calls (sign-out, event unpublished, expiry).
  if (!page) {
    return (
      <>
        {strip}
        <p className="flash error" role="alert">Your sign-in has ended. Sign out and ask for a new code.</p>
      </>
    );
  }
  const base = `/events/${eventId}`;
  const countText = `${page.totalCount} ${page.totalCount === 1 ? "photo" : "photos"} found`;
  const shop = galleryShop(offer?.list, offer?.entitlements, page.totalCount);
  const flash = readOrderFlash(query);
  const faceFlash = readFaceFlash({ n: first(query.fn), e: first(query.fe), c: first(query.fc), a: first(query.fa) });
  const orderId = newOrderId();
  return (
    <>
      {strip}
      <div className={styles.summary}>
        <h2 id="gallery-title">Your photos</h2>
        <p className={styles.count} role="status">Gallery live · {countText}</p>
      </div>
      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
      {face ? (
        <SelfiePanel
          eventId={eventId}
          view={face.view}
          enrollment={face.enrollment}
          flash={faceFlash}
          fewPhotos={page.totalCount < FEW_PHOTOS}
          storageKey={panelKey}
        />
      ) : null}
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
            checkCoupon={checkCoupon}
            classes={styles}
          />
          <p className={styles.note}>
            Previews are watermarked. Links expire after a few minutes; reload the page if one stops working.
            Think a photo of you is missing? <Link href="/contact">Contact support</Link> with your event and bib number.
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
            <h3 id="empty-title">{cursor ? "No more photos" : "No photos matched your bib yet"}</h3>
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
    </>
  );
}
