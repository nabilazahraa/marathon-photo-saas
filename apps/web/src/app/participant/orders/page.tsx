import { cookies } from "next/headers";
import Link from "next/link";
import type { SearchParams } from "../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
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
import { participantCookiePolicy } from "../../../lib/participant-auth.ts";
import { loadAllGalleryPhotos, type AllGalleryPhotos } from "../../../lib/participant-gallery.ts";
import { participantApi, signedInEventId } from "../../../server/participant.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { buyPackage, downloadPhoto, startCheckout } from "./actions.ts";
import { OrdersView } from "./OrdersView.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photo orders · Marathon Photo", robots: { index: false } };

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
  const flash = readOrderFlash(await searchParams);
  let list: OrderList | null = null;
  let entitlements: EntitlementList | null = null;
  let downloads: { photos: DownloadablePhoto[]; incomplete: boolean } = { photos: [], incomplete: false };
  let signInError = flash.error;
  let galleryHref: string | null = null;
  if (orders) {
    try {
      list = await orders.list();
      // P5-011: the way back to the runner's own gallery (the event comes from the session).
      const eventId = await signedInEventId().catch(() => null);
      galleryHref = eventId ? `/events/${eventId}/me` : null;
      entitlements = await orders.entitlements().catch(() => null);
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
        <main className="directory-main" id="main-content" style={{ maxWidth: 760, padding: "32px 16px" }}>
          <h1>Your photo orders</h1>
          {signInError ? <p className="flash error" role="alert">{signInError}</p> : null}
          <p>Sign in with the code we email to your registered address to see and buy your photos.</p>
          <Link className="button" href="/">Find your event</Link>
        </main>
      )}
      <PublicFooter />
    </>
  );
}
