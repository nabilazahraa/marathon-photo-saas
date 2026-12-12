import { formatMinor } from "../../../components/format.ts";
import { orderLabel, overlapsOpenPayment } from "../../../lib/gallery-shop.ts";
import {
  canCheckout,
  priceFor,
  stateLabel,
  type DownloadablePhoto,
  type EntitlementList,
  type OrderList,
} from "../../../lib/orders.ts";

type FormAction = string | ((formData: FormData) => void | Promise<void>);

export interface OrdersViewProps {
  list: OrderList;
  /** Fresh UUIDv4 rendered into the package form, so a double submit replays one order. */
  newOrderId: string;
  notice?: string | null;
  error?: string | null;
  buyPackage: FormAction;
  startCheckout: FormAction;
  /** P5-003: what the runner owns; downloads work while the gallery is open. */
  entitlements?: EntitlementList | null;
  /** P5-008: the photos to offer for download (all gallery photos for "all my photos"). */
  downloads?: DownloadablePhoto[];
  /** P5-008: the gallery could not be read in full; ask the runner to reload. */
  downloadsIncomplete?: boolean;
  downloadPhoto?: FormAction;
  /** P5-011: the runner's own gallery, where photos are chosen and bought. */
  galleryHref?: string | null;
}

function Downloads({ entitlements, downloads, downloadsIncomplete, downloadPhoto }: OrdersViewProps) {
  if (!entitlements || entitlements.entitlements.length === 0 || !downloadPhoto) return null;
  const all = entitlements.entitlements.some((entry) => entry.accessKind === "event_all");
  const photos = downloads ?? [];
  return (
    <section aria-labelledby="downloads-title">
      <h2 id="downloads-title">Your downloads</h2>
      {!entitlements.galleryOpen ? (
        <p className="muted">This gallery is closed, so downloads are no longer available.</p>
      ) : (
        <>
          {all ? <p>You own all your photos from this event, including any added later.</p> : null}
          {downloadsIncomplete ? (
            <p className="flash error" role="alert">
              We couldn&apos;t load all your photos just now. Reload the page to try again.
            </p>
          ) : null}
          {photos.length > 0 ? (
            <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: "12px", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))" }}>
              {photos.map((photo, index) => (
                <li key={photo.photoId} className="card" style={{ display: "flex", flexDirection: "column", gap: "8px", margin: 0 }}>
                  {photo.thumbnailUrl ? (
                    // Short-lived signed links to watermarked thumbnails: no image optimizer.
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={photo.thumbnailUrl}
                      alt={`Your photo ${index + 1} of ${photos.length}`}
                      loading="lazy"
                      decoding="async"
                      referrerPolicy="no-referrer"
                      style={{ width: "100%", height: "auto", borderRadius: "6px" }}
                    />
                  ) : (
                    <span>Photo {index + 1}</span>
                  )}
                  <form action={downloadPhoto}>
                    <input type="hidden" name="photoId" value={photo.photoId} />
                    <button type="submit" aria-label={`Download photo ${index + 1} of ${photos.length}`}>Download</button>
                  </form>
                </li>
              ))}
            </ul>
          ) : downloadsIncomplete ? null : (
            <p className="muted">
              {all ? "Your photos will appear here as soon as they are in your gallery." : "Your photos will appear here once they are ready."}
            </p>
          )}
          <p className="section-note">
            Each download is the full-quality original without a watermark. A download link works for two minutes;
            click Download again for a new one. Thumbnails also expire after a few minutes: reload the page if one
            stops showing. Downloads stay available until the gallery closes.
          </p>
        </>
      )}
    </section>
  );
}

const wrap = { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "12px" } as const;

function Offer({ list, newOrderId, buyPackage, galleryHref }: OrdersViewProps) {
  if (list.galleryMode === "free") {
    return (
      <section className="card" aria-labelledby="offer-title">
        <h2 id="offer-title">Your photos are free</h2>
        <p className="muted">The organizer has made this event&apos;s photos free for every runner.</p>
        {list.ownsAllEventPhotos ? (
          <p role="status">You have access to all your photos.</p>
        ) : (
          <form action={buyPackage}>
            <input type="hidden" name="newOrderId" value={newOrderId} />
            <button type="submit">Get all my photos</button>
          </form>
        )}
      </section>
    );
  }
  if (list.galleryMode === "prepaid") {
    return (
      <section className="card" aria-labelledby="offer-title">
        <h2 id="offer-title">Photos are prepaid</h2>
        <p className="muted">Access comes with your race voucher. There is nothing to buy here.</p>
      </section>
    );
  }
  if (!list.paymentsReady) {
    return (
      <section className="card" aria-labelledby="offer-title">
        <h2 id="offer-title">Purchases are not open yet</h2>
        <p className="muted">The organizer has not set up payments for this event. Try again later.</p>
      </section>
    );
  }
  const pkg = priceFor(list, "all_event_photos");
  const single = priceFor(list, "single_photo");
  return (
    <section className="card" aria-labelledby="offer-title">
      <h2 id="offer-title">Buy your photos</h2>
      {list.ownsAllEventPhotos ? (
        <p role="status">You own all your photos from this event.</p>
      ) : (
        <>
          {/* P5-011: photos are chosen and bought in the gallery; this page keeps the receipts. */}
          {single ? (
            <p className="muted">
              Single photos cost {formatMinor(single.priceMinor, single.currency)} each. Tick the ones you want in your gallery.
            </p>
          ) : null}
          {pkg && !single ? (
            <p className="muted">All your photos cost {formatMinor(pkg.priceMinor, pkg.currency)}. Buy them in your gallery.</p>
          ) : null}
          {!pkg && !single ? <p className="muted">Nothing is on sale right now.</p> : null}
          {galleryHref && (pkg || single) ? <a className="button" href={galleryHref}>Choose photos in your gallery</a> : null}
        </>
      )}
    </section>
  );
}

export function OrdersView(props: OrdersViewProps) {
  const { list, notice, error, startCheckout, galleryHref } = props;
  return (
    <main className="directory-main" id="main-content" style={{ maxWidth: 760, padding: "32px 16px" }}>
      <h1>Your photo orders</h1>
      {galleryHref ? (
        <p>
          <a className="button button-outline" href={galleryHref}>← Back to your photos</a>
        </p>
      ) : null}
      {notice ? <p className="flash notice" role="status">{notice}</p> : null}
      {error ? <p className="flash error" role="alert">{error}</p> : null}
      <Offer {...props} />
      <Downloads {...props} />
      <section aria-labelledby="orders-title">
        <h2 id="orders-title">Orders</h2>
        {list.orders.length === 0 ? (
          <p className="muted">You have no orders yet.</p>
        ) : (
          <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {list.orders.map((order) => (
              <li key={order.id} className="card">
                <div style={{ ...wrap, justifyContent: "space-between" }}>
                  <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>Order {order.orderReference}</h3>
                  <span>{stateLabel(order.state)}</span>
                </div>
                <p>
                  {orderLabel(order)}: <strong>{formatMinor(order.totalMinor, order.currency)}</strong>
                  {order.coupon && order.discountMinor && order.subtotalMinor
                    ? ` (${formatMinor(order.subtotalMinor, order.currency)} less ${formatMinor(order.discountMinor, order.currency)} with coupon ${order.coupon.name})`
                    : null}
                </p>
                {canCheckout(order) && overlapsOpenPayment(list.orders, order.items, order.id) ? (
                  <p className="muted">This order waits until the payment you already started is finished or cancelled.</p>
                ) : canCheckout(order) ? (
                  <form action={startCheckout}>
                    <input type="hidden" name="orderId" value={order.id} />
                    <button type="submit" aria-label={`Continue to payment for order ${order.orderReference}`}>
                      Continue to payment
                    </button>
                  </form>
                ) : null}
                {order.state === "awaiting_payment" ? (
                  <p className="muted">
                    Waiting for payment. Your photos unlock once payment is confirmed.{" "}
                    <a href={`/participant/orders/${order.id}/pay`}>Go to payment</a>
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
