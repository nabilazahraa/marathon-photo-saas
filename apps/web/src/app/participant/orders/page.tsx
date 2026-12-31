import { cookies } from "next/headers";
import Link from "next/link";
import type { SearchParams } from "../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { HelpPanel } from "../../../components/HelpPanel.tsx";
import { helpOrders } from "../../../lib/help-orders.ts";
import type { PublicEvent } from "../../../lib/types.ts";
import { publicClient } from "../../../server/public-api.ts";
import { sendMessage } from "../../contact/actions.ts";
import {
  describeOrderError,
  downloadablePhotos,
  newOrderId,
  OrderApiError,
  readOrderFlash,
  type DownloadablePhoto,
  type EntitlementList,
  type OrderList,
} from "../../../lib/orders.ts";
import { noticeTone } from "../../../lib/checkout.ts";
import { participantCookiePolicy } from "../../../lib/participant-auth.ts";
import { loadAllGalleryPhotos, type AllGalleryPhotos } from "../../../lib/participant-gallery.ts";
import { participantApi, signedInEventId } from "../../../server/participant.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { buyPackage, downloadPhoto, startCheckout } from "./actions.ts";
import { OrdersView } from "./OrdersView.tsx";
import "./checkout.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photo orders · Fotosho", robots: { index: false } };

/** The runner's gallery photos (for thumbnails and "all my photos"), or null on failure. */
async function galleryPhotos(): Promise<AllGalleryPhotos | null> {
  const api = await participantApi();
  if (!api) return null;
  const session = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
  return loadAllGalleryPhotos(api, session).catch(() => null);
}

/** P5-008: what gets a Download button; the gallery is read only when something is owned.
 * `incomplete` tells the runner to reload when the gallery could not be read in full. */
async function downloadsFor(
  entitlements: EntitlementList | null,
): Promise<{ photos: DownloadablePhoto[]; incomplete: boolean }> {
  if (!entitlements?.galleryOpen || entitlements.entitlements.length === 0) return { photos: [], incomplete: false };
  const gallery = await galleryPhotos();
  return {
    photos: downloadablePhotos(entitlements, gallery?.photos ?? []),
    incomplete: !gallery?.complete,
  };
}

export default async function ParticipantOrdersPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const orders = await participantOrdersClient();
  const query = await searchParams;
  const flash = readOrderFlash(query);
  let list: OrderList | null = null;
  let entitlements: EntitlementList | null = null;
  let downloads: { photos: DownloadablePhoto[]; incomplete: boolean } = { photos: [], incomplete: false };
  let signInError = flash.error;
  let galleryHref: string | null = null;
  let helpEvent: { id: string; name: string | null } | null = null;
  if (orders) {
    try {
      list = await orders.list();
      // P5-011: the way back to the runner's own gallery (the event comes from the session).
      const eventId = await signedInEventId().catch(() => null);
      galleryHref = eventId ? `/events/${eventId}` : null;
      // P6-063: the Help panel names the event; without its name the panel still works.
      [entitlements, helpEvent] = await Promise.all([
        orders.entitlements().catch(() => null),
        eventId
          ? publicClient().get<PublicEvent>(`/v1/events/${eventId}`).then(({ name }) => ({ id: eventId, name }), () => ({ id: eventId, name: null }))
          : null,
      ]);
      downloads = await downloadsFor(entitlements);
    } catch (error) {
      // An expired, revoked or suspended session (the API answers 401; a closed gallery
      // suspends sessions) shows the sign-in prompt; any other failure is an error page.
      if (!(error instanceof OrderApiError) || error.status !== 401) throw error;
      signInError = describeOrderError(error);
    }
  }
  return (
    <>
      <PublicHeader />
      {orders && list ? (
        <OrdersView
          list={list}
          newOrderId={newOrderId()}
          notice={flash.notice}
          noticeTone={noticeTone(query)}
          error={flash.error}
          buyPackage={buyPackage}
          startCheckout={startCheckout}
          entitlements={entitlements}
          downloads={downloads.photos}
          downloadsIncomplete={downloads.incomplete}
          downloadPhoto={downloadPhoto}
          galleryHref={galleryHref}
        />
      ) : (
        <main className="hm hm-co-page" id="main-content">
          <div className="hm-container hm-co-ord hm-co-ord--narrow">
            <h1 className="hm-co__h">Your photo orders</h1>
            {signInError ? <p className="hm-co-flash hm-co-flash--error" role="alert">{signInError}</p> : null}
            <p className="hm-co-lead">Sign in with the code we email to your registered address to see and buy your photos.</p>
            <div>
              <Link className="hm-btn hm-btn--primary" href="/">Find your event</Link>
            </div>
          </div>
        </main>
      )}
      <HelpPanel place={orders && list ? "orders" : "sign-in"} event={helpEvent} orders={helpOrders(list)} action={sendMessage} />
      <PublicFooter />
    </>
  );
}
