import Link from "next/link";
import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../components/Flash.tsx";
import { ApiError } from "../../../lib/api-client.ts";
import { readFaceFlash } from "../../../lib/face.ts";
import { DOWNLOAD_ALL_MIN } from "../../../lib/download-all.ts";
import { galleryShop } from "../../../lib/gallery-shop.ts";
import { parseUuid } from "../../../lib/ids.ts";
import { downloadablePhotos, newOrderId, readOrderFlash, type EntitlementList, type OrderList } from "../../../lib/orders.ts";
import {
  participantCookiePolicy,
  unpackChallenge,
  type ParticipantApi,
  type ParticipantContext,
} from "../../../lib/participant-auth.ts";
import { galleryCursor, loadGallery } from "../../../lib/participant-gallery.ts";
import type { PublicEvent } from "../../../lib/types.ts";
import { DownloadAll } from "../../../components/DownloadAll.tsx";
import { EventHero, EventStrip } from "../../../components/EventHeader.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { EventCounter } from "../../../components/VisitCounter.tsx";
import { currentParticipant, participantApi } from "../../../server/participant.ts";
import { faceState } from "../../../server/participant-face.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { helpOrders } from "../../../lib/help-orders.ts";
import { publicClient } from "../../../server/public-api.ts";
import { buyNow, buyPackage, checkCoupon, downloadLink, hidePhoto, listDownloads, startCheckout } from "../../participant/orders/actions.ts";
import { sendMessage } from "../../contact/actions.ts";
import { SelfiePanel } from "./me/face/SelfiePanel.tsx";
import { EmailSuggestion } from "../../../components/EmailSuggestion.tsx";
import { HelpPanel } from "../../../components/HelpPanel.tsx";
import { GallerySignOut, GalleryShopView } from "./me/GalleryShopView.tsx";
import styles from "./me/gallery.module.css";
import { requestCode, signOut, verifyCode } from "./sign-in/actions.ts";
import "../../../components/download-all.css";
import "./event.css";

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
  const signedIn = participant !== null && api !== null;
  // P6-018 (round 14 boards): the header sits on the event's cover. A signed-in runner gets no
  // "Staff sign in" (owner decision, 16 December 2026).
  return (
    <div className="hm hm-event">
      <EventCounter eventId={eventId} signedIn={signedIn} />
      <PublicHeader onPhoto staffSignIn={!signedIn} />
      <main className="hm-event__main" id="main-content">
        {/* Only published events are public, and a published event's gallery is open
            (owner decision 7 Dec 2026, P4-002); unpublished events are not found. */}
        {participant && api ? (
          <>
            <EventStrip event={event} />
            <RunnerGallery eventId={eventId} eventName={event.name} participant={participant} api={api} query={query} />
          </>
        ) : (
          <>
            <EventHero event={event}>
              <FindPhotos eventId={eventId} query={query} />
            </EventHero>
            <section className="hm-get" aria-labelledby="benefits-title">
              <div className="hm-container hm-get__grid">
                <h2 id="benefits-title">What you get</h2>
                <ul className="hm-get__list">
                  <li>Every matched photo of you</li>
                  <li>Watermarked previews</li>
                  <li>Full-quality downloads</li>
                </ul>
              </div>
            </section>
            <HelpPanel place="sign-in" event={{ id: eventId, name: event.name }} action={sendMessage} />
          </>
        )}
      </main>
      <PublicFooter />
    </div>
  );
}

/** Not signed in: the email, then the code, in the same card (the panel on the hero). */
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
    <section className="hm-find" aria-labelledby="find-title">
      <h2 id="find-title">Find your race photos</h2>
      {notice ? <p className="flash notice" role="status">{notice}</p> : null}
      {error ? <p className="flash error" role="alert" id={ERROR_ID}>{error}</p> : null}
      {codeStep ? (
        <>
          <p>
            If that email is on the event&rsquo;s roster, we have emailed it a 6-digit code. It expires in
            10 minutes and works once.
          </p>
          <form className="hm-find__form" action={verifyCode.bind(null, eventId)}>
            <div className="hm-field">
              <label htmlFor="find-code">Sign-in code</label>
              <input
                id="find-code"
                className="hm-field__code"
                name="code"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9 \-]{6,9}"
                maxLength={9}
                required
                autoFocus
                {...fieldError(errorKey === "refused")}
              />
            </div>
            <button type="submit" className="hm-btn hm-btn--primary hm-find__submit">Show my photos</button>
          </form>
          <p className="hm-find__terms">
            No email? Check spam, or <Link className="hm-link" href={`/events/${eventId}`}>use a different email or ask for a new code</Link>.
            A new code replaces the old one.
          </p>
          <Terms />
        </>
      ) : (
        <>
          <p>Enter the email address you registered with. We email you a one-time code.</p>
          <form className="hm-find__form" action={requestCode.bind(null, eventId)}>
            <div className="hm-field">
              <label htmlFor="find-email">Email you registered with</label>
              <input
                id="find-email"
                name="email"
                type="email"
                autoComplete="email"
                maxLength={320}
                required
                {...fieldError(errorKey === "invalid")}
              />
              <EmailSuggestion inputId="find-email" />
            </div>
            <button type="submit" className="hm-btn hm-btn--primary hm-find__submit">Email me a code</button>
          </form>
          <Terms />
        </>
      )}
    </section>
  );
}

/** The terms line, under both steps: signing in finishes on the code step. */
function Terms() {
  return (
    <p className="hm-find__terms">
      By signing in you agree to the <Link className="hm-link" href="/terms">terms</Link>; see how we handle your data in the{" "}
      <Link className="hm-link" href="/privacy">privacy policy</Link>.
    </p>
  );
}

/** Signed in: the runner's photos (P4-002), buying (P5-011) and selfie search, in place. */
async function RunnerGallery({
  eventId,
  eventName,
  participant,
  api,
  query,
}: {
  eventId: string;
  eventName: string;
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
  const who = (
    <div className="hm-who">
      <span>Signed in, bib {participant.bibNumber}</span>
      <Link className="hm-btn hm-btn--secondary hm-btn--small" href="/participant/orders">Your orders</Link>
      <GallerySignOut action={signOut.bind(null, eventId)} storageKey={storageKey} />
    </div>
  );
  // The session ended between the two calls (sign-out, event unpublished, expiry).
  if (!page) {
    return (
      <div className="hm-container hm-gal">
        <section className="hm-find hm-find--state" aria-label="Your sign-in has ended">
          {who}
          <p className="flash error" role="alert">Your sign-in has ended. Sign out and ask for a new code.</p>
        </section>
        <HelpPanel place="sign-in" event={{ id: eventId, name: eventName }} action={sendMessage} />
      </div>
    );
  }
  const base = `/events/${eventId}`;
  const countText = `${page.totalCount} ${page.totalCount === 1 ? "photo" : "photos"} found`;
  const shop = galleryShop(offer?.list, offer?.entitlements, page.totalCount);
  const ownedCount = shop.ownsAll ? page.totalCount : shop.owned.length;
  const paidElsewhere = downloadablePhotos(offer?.entitlements ?? null, []).length > 0;
  const flash = readOrderFlash(query);
  const faceFlash = readFaceFlash({ n: first(query.fn), e: first(query.fe), c: first(query.fc), a: first(query.fa) });
  const orderId = newOrderId();
  return (
    <div className="hm-container hm-gal">
      <div className="hm-gal__top">
        <div>
          <h2 id="gallery-title">Your photos</h2>
          <p role="status">Gallery live · {countText}</p>
        </div>
        {who}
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
      {page.totalCount > 0 && shop.downloadsOpen && ownedCount >= DOWNLOAD_ALL_MIN ? (
        // Here and not in GalleryShopView, which starts afresh on every gallery page: a run of
        // downloads goes on while the runner turns the pages.
        <DownloadAll label={shop.ownsAll ? "Download all" : "Download all you own"} eventId={eventId} list={listDownloads} link={downloadLink} />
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
            downloadLink={downloadLink}
            hidePhoto={hidePhoto}
            checkCoupon={checkCoupon}
            classes={styles}
          />
          <p className={styles.note}>
            Previews are watermarked. Links expire after a few minutes; reload the page if one stops working.
            Think a photo of you is missing? <Link className="hm-link" href="/contact">Contact support</Link> with your event and bib number.
          </p>
          <nav className={styles.pager} aria-label="Gallery pages">
            {cursor ? <Link className="hm-btn hm-btn--secondary" href={base}>First page</Link> : null}
            {page.nextCursor ? (
              <Link className="hm-btn hm-btn--secondary" href={`${base}?cursor=${encodeURIComponent(page.nextCursor)}`}>
                More photos
              </Link>
            ) : null}
          </nav>
        </>
      ) : (
        <section className="hm-find hm-find--state" aria-labelledby="empty-title">
          <h3 id="empty-title">{cursor ? "No more photos" : "No photos matched your bib yet"}</h3>
          <p>
            {cursor
              ? "You have reached the end of your photos."
              : "Photos appear here once the organizer has matched and published them. Check back later."}
          </p>
          {!cursor && paidElsewhere ? (
            <p>Photos you already have are in <Link className="hm-link" href="/participant/orders">your orders</Link>.</p>
          ) : null}
          <p>
            Think a photo of you is missing? <Link className="hm-link" href="/contact">Contact support</Link> with your event and bib number.
          </p>
          {cursor ? <p><Link className="hm-link" href={base}>Back to the first page</Link></p> : null}
        </section>
      )}
      <HelpPanel place="gallery" event={{ id: eventId, name: eventName }} orders={helpOrders(offer?.list)} action={sendMessage} />
    </div>
  );
}
