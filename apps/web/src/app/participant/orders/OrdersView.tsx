import { DownloadAll, type DownloadAllProps } from "../../../components/DownloadAll.tsx";
import { formatMinor } from "../../../components/format.ts";
import { DOWNLOAD_ALL_MIN } from "../../../lib/download-all.ts";
import { orderLabel, overlapsOpenPayment } from "../../../lib/gallery-shop.ts";
import { stateTone, type NoticeTone } from "../../../lib/checkout.ts";
import {
  canCheckout,
  priceFor,
  stateLabel,
  type DownloadablePhoto,
  type EntitlementList,
  type Order,
  type OrderList,
} from "../../../lib/orders.ts";

type FormAction = string | ((formData: FormData) => void | Promise<void>);

export interface OrdersViewProps {
  list: OrderList;
  /** Fresh UUIDv4 rendered into the package form, so a double submit replays one order. */
  newOrderId: string;
  notice?: string | null;
  /** P6-037: how the notice is drawn (the finish flag when the photos are ready). */
  noticeTone?: NoticeTone;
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
  /** P6-068: "Download all", shown from two photos. */
  downloadAll?: Pick<DownloadAllProps, "list" | "link">;
  /** P5-011: the runner's own gallery, where photos are chosen and bought. */
  galleryHref?: string | null;
}

/** The offer's heading: h3 inside "Your downloads" (an h2), h2 on its own under the page
 * title, so heading levels never skip. */
type OfferHeadingLevel = "h2" | "h3";

function Offer({ list, newOrderId, buyPackage, galleryHref, level }: OrdersViewProps & { level: OfferHeadingLevel }) {
  const Heading = level;
  if (list.galleryMode === "free") {
    return (
      <>
        <Heading id="offer-title">Your photos are free</Heading>
        <p>The organizer has made this event&apos;s photos free for every runner.</p>
        {list.ownsAllEventPhotos ? (
          <p role="status" className="hm-co-more__own">You have access to all your photos.</p>
        ) : (
          <form action={buyPackage}>
            <input type="hidden" name="newOrderId" value={newOrderId} />
            <button type="submit" className="hm-btn hm-btn--primary">Get all my photos</button>
          </form>
        )}
      </>
    );
  }
  if (list.galleryMode === "prepaid") {
    return (
      <>
        <Heading id="offer-title">Photos are prepaid</Heading>
        <p>Access comes with your race voucher. There is nothing to buy here.</p>
      </>
    );
  }
  if (!list.paymentsReady) {
    return (
      <>
        <Heading id="offer-title">Purchases are not open yet</Heading>
        <p>The organizer has not set up payments for this event. Try again later.</p>
      </>
    );
  }
  const pkg = priceFor(list, "all_event_photos");
  const single = priceFor(list, "single_photo");
  return (
    <>
      <Heading id="offer-title">Buy your photos</Heading>
      {list.ownsAllEventPhotos ? (
        <p role="status" className="hm-co-more__own">You own all your photos from this event.</p>
      ) : (
        <>
          {/* P5-011: photos are chosen and bought in the gallery; this page keeps the receipts. */}
          {single ? (
            <p>Single photos cost {formatMinor(single.priceMinor, single.currency)} each. Tick the ones you want in your gallery.</p>
          ) : null}
          {pkg && !single ? <p>All your photos cost {formatMinor(pkg.priceMinor, pkg.currency)}. Buy them in your gallery.</p> : null}
          {!pkg && !single ? <p>Nothing is on sale right now.</p> : null}
          {galleryHref && (pkg || single) ? (
            <a className="hm-btn hm-btn--secondary" href={galleryHref}>Choose photos in your gallery</a>
          ) : null}
        </>
      )}
    </>
  );
}

/** The offer as the quiet secondary box: beside the downloads, or on its own. */
function OfferBox({ level, ...props }: OrdersViewProps & { level: OfferHeadingLevel }) {
  return (
    <aside className="hm-co-more" aria-labelledby="offer-title">
      <Offer {...props} level={level} />
    </aside>
  );
}

function hasDownloads({ entitlements, downloadPhoto }: OrdersViewProps): boolean {
  return Boolean(entitlements && entitlements.entitlements.length > 0 && downloadPhoto);
}

function Downloads(props: OrdersViewProps) {
  const { entitlements, downloads, downloadsIncomplete, downloadPhoto, downloadAll } = props;
  if (!entitlements || !hasDownloads(props) || !downloadPhoto) return null;
  const all = entitlements.entitlements.some((entry) => entry.accessKind === "event_all");
  const photos = downloads ?? [];
  return (
    <section className="hm-co-sec" aria-labelledby="downloads-title">
      <div className="hm-co-shead">
        <h2 id="downloads-title">Your downloads</h2>
        {entitlements.galleryOpen ? <p>Full quality, no watermark, until the gallery closes.</p> : null}
      </div>
      <div className="hm-co-owns-row">
        <div className="hm-co-owns-main">
          {!entitlements.galleryOpen ? (
            <p className="hm-co-muted">This gallery is closed, so downloads are no longer available.</p>
          ) : (
            <>
              {all ? <p>You own all your photos from this event, including any added later.</p> : null}
              {downloadsIncomplete ? (
                <p className="hm-co-flash hm-co-flash--error" role="alert">
                  We couldn&apos;t load all your photos just now. Reload the page to try again.
                </p>
              ) : null}
              {downloadAll && photos.length >= DOWNLOAD_ALL_MIN ? <DownloadAll label="Download all" eventId={null} {...downloadAll} /> : null}
              {photos.length > 0 ? (
                <ul className="hm-co-owns">
                  {photos.map((photo, index) => (
                    <li key={photo.photoId} className="hm-co-own">
                      {photo.thumbnailUrl ? (
                        <span className="hm-co-thumb">
                          {/* Short-lived signed links to watermarked thumbnails: no image optimizer. */}
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={photo.thumbnailUrl}
                            alt={`Your photo ${index + 1} of ${photos.length}`}
                            loading="lazy"
                            decoding="async"
                            referrerPolicy="no-referrer"
                          />
                        </span>
                      ) : (
                        <span className="hm-co-thumb hm-co-thumb--none">Photo {index + 1}</span>
                      )}
                      <form action={downloadPhoto}>
                        <input type="hidden" name="photoId" value={photo.photoId} />
                        <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small" aria-label={`Download photo ${index + 1} of ${photos.length}`}>
                          Download
                        </button>
                      </form>
                    </li>
                  ))}
                </ul>
              ) : downloadsIncomplete ? null : (
                <p className="hm-co-muted">
                  {all ? "Your photos will appear here as soon as they are in your gallery." : "Your photos will appear here once they are ready."}
                </p>
              )}
            </>
          )}
        </div>
        <OfferBox {...props} level="h3" />
      </div>
      {entitlements.galleryOpen ? (
        <p className="hm-co-note">
          A download link works for two minutes; click Download again for a new one. Previews also expire after a few
          minutes: reload the page if one stops showing.
        </p>
      ) : null}
    </section>
  );
}

function OrderRow({ order, orders, startCheckout }: { order: Order; orders: Order[]; startCheckout: FormAction }) {
  const coupon =
    order.coupon && order.discountMinor && order.subtotalMinor
      ? `${formatMinor(order.subtotalMinor, order.currency)} less ${formatMinor(order.discountMinor, order.currency)} with coupon ${order.coupon.name}`
      : null;
  const waits = canCheckout(order) && overlapsOpenPayment(orders, order.items, order.id);
  const extra =
    coupon !== null || canCheckout(order) || order.state === "awaiting_payment";
  return (
    <li className="hm-co-olist__row">
      <h3 className="hm-co-olist__ref">Order {order.orderReference}</h3>
      <span className="hm-co-olist__what">{orderLabel(order)}</span>
      <strong className="hm-co-olist__amt">{formatMinor(order.totalMinor, order.currency)}</strong>
      <span className={stateTone(order.state) === "ok" ? "hm-co-olist__st hm-co-olist__st--ok" : "hm-co-olist__st"}>{stateLabel(order.state)}</span>
      {extra ? (
        <div className="hm-co-olist__x">
          {coupon ? <span>{coupon}</span> : null}
          {waits ? (
            <span>This order waits until the payment you already started is finished or cancelled.</span>
          ) : canCheckout(order) ? (
            <form action={startCheckout}>
              <input type="hidden" name="orderId" value={order.id} />
              <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small" aria-label={`Continue to payment for order ${order.orderReference}`}>
                Continue to payment
              </button>
            </form>
          ) : null}
          {order.state === "awaiting_payment" ? (
            <span>
              Waiting for payment. Your photos are ready once payment is confirmed.{" "}
              <a className="hm-link hm-co-tap" href={`/participant/orders/${order.id}/pay`}>Go to payment</a>
            </span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function Notice({ notice, tone }: { notice: string; tone: NoticeTone }) {
  if (tone === "error") return <p className="hm-co-flash hm-co-flash--error" role="alert">{notice}</p>;
  if (tone === "finish") {
    return (
      <p className="hm-co-flash hm-co-flash--fin" role="status">
        <span className="hm-co-flag" aria-hidden="true" />
        {notice}
      </p>
    );
  }
  return <p className="hm-co-flash" role="status">{notice}</p>;
}

/** P6-037 (round 33): the notice (on the finish flag when photos are ready), downloads first
 * with buying more as a quiet box beside them, the expiry note, then the order list. */
export function OrdersView(props: OrdersViewProps) {
  const { list, notice, noticeTone: tone = "plain", error, startCheckout, galleryHref } = props;
  return (
    <main className="hm hm-co-page" id="main-content">
      <div className="hm-container hm-co-ord">
        <div className="hm-co-ord__head">
          <h1 className="hm-co__h">Your photo orders</h1>
          {galleryHref ? <a className="hm-link hm-co-back" href={galleryHref}>Back to your photos</a> : null}
        </div>
        {notice ? <Notice notice={notice} tone={tone} /> : null}
        {error ? <p className="hm-co-flash hm-co-flash--error" role="alert">{error}</p> : null}
        {hasDownloads(props) ? <Downloads {...props} /> : <OfferBox {...props} level="h2" />}
        <section className="hm-co-sec" aria-labelledby="orders-title">
          <div className="hm-co-shead">
            <h2 id="orders-title">Orders</h2>
          </div>
          {list.orders.length === 0 ? (
            <p className="hm-co-muted">You have no orders yet.</p>
          ) : (
            <ul className="hm-co-olist">
              {list.orders.map((order) => (
                <OrderRow key={order.id} order={order} orders={list.orders} startCheckout={startCheckout} />
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
