import { cookies } from "next/headers";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import { OrderApiError, parseUuidValue, type Order } from "../../../../../lib/orders.ts";
import { participantCookiePolicy } from "../../../../../lib/participant-auth.ts";
import { loadAllGalleryPhotos } from "../../../../../lib/participant-gallery.ts";
import { participantApi, signedInEventId } from "../../../../../server/participant.ts";
import { participantOrdersClient } from "../../../../../server/participant-orders.ts";
import { payTestOrder } from "../../actions.ts";
import { PaymentView } from "./PaymentView.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Payment · Marathon Photo", robots: { index: false } };

/** Watermarked thumbnails for the order's photos; none when the gallery cannot be read
 * (the page then lists the photos by number). */
async function thumbnailsFor(order: Order | null): Promise<Record<string, string>> {
  const wanted = new Set(order?.items.flatMap((item) => (item.photoId ? [item.photoId] : [])) ?? []);
  if (wanted.size === 0 || order?.state !== "awaiting_payment") return {};
  try {
    const api = await participantApi();
    if (!api) return {};
    const session = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
    const gallery = await loadAllGalleryPhotos(api, session);
    return Object.fromEntries(
      (gallery?.photos ?? []).filter((photo) => wanted.has(photo.photoId)).map((photo) => [photo.photoId, photo.thumbnailUrl]),
    );
  } catch {
    return {};
  }
}

/** P5-005 test payment page. Stands in for the payment gateway (Easypaisa after the demo)
 * on test and flagged development stacks; no money moves. The order is paid only when the
 * API's verified webhook path confirms it. P5-011: it shows what is being bought and leads
 * back to the runner's gallery. */
export default async function TestPaymentPage({ params }: { params: Promise<{ orderId: string }> }) {
  const orderId = parseUuidValue((await params).orderId);
  const orders = await participantOrdersClient();
  let order: Order | null = null;
  if (orders && orderId) {
    try {
      order = await orders.get(orderId);
    } catch (error) {
      if (!(error instanceof OrderApiError) || (error.status !== 401 && error.status !== 404)) throw error;
    }
  }
  const [thumbnails, eventId] = await Promise.all([thumbnailsFor(order), signedInEventId().catch(() => null)]);
  return (
    <>
      <PublicHeader />
      <main className="directory-main" id="main-content" style={{ maxWidth: 560, padding: "32px 16px" }}>
        <h1>Payment</h1>
        <PaymentView
          order={order}
          thumbnails={thumbnails}
          galleryHref={eventId ? `/events/${eventId}/me` : null}
          pay={payTestOrder}
        />
      </main>
      <PublicFooter />
    </>
  );
}
