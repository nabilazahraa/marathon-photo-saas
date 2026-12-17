import { formatMinor } from "../../../../../components/format.ts";
import { orderLabel } from "../../../../../lib/gallery-shop.ts";
import { backLink } from "../../../../../lib/checkout.ts";
import type { Order } from "../../../../../lib/orders.ts";

type FormAction = string | ((formData: FormData) => void | Promise<void>);

export interface PaymentViewProps {
  /** The order to pay, or null when it is not this runner's or nobody is signed in. */
  order: Order | null;
  /** Watermarked thumbnails of the runner's gallery photos, by photo id. */
  thumbnails: Record<string, string>;
  /** The runner's own gallery, or null when the session does not name one. */
  galleryHref: string | null;
  pay: FormAction;
}

/** P5-011: what the runner is paying for (their chosen photos or all their photos), the
 * total, Pay and a way back. The page itself is the P5-005 test payment page (automated tests
 * only since P5-012). P6-037 restyled it as the round 33 receipt; what it shows is unchanged:
 * the photo previews and order reference here predate round 33 and stay on this test page. */
export function PaymentView({ order, thumbnails, galleryHref, pay }: PaymentViewProps) {
  const way = backLink(galleryHref);
  const back = <a className="hm-link hm-co-back" href={way.href}>{way.label}</a>;
  if (!order) {
    return (
      <section className="hm-co-state">
        <p>This order is not available. Sign in again or go back to your photos.</p>
        {back}
      </section>
    );
  }
  if (order.state !== "awaiting_payment") {
    return (
      <section className="hm-co-state">
        <p>This order does not need payment now.</p>
        {back}
      </section>
    );
  }
  const singles = order.items.filter((item) => item.productKind === "single_photo" && item.photoId);
  const everything = order.items.some((item) => item.productKind === "all_event_photos");
  const total = formatMinor(order.totalMinor, order.currency);
  return (
    <section className="hm-co-rcpt" aria-labelledby="pay-title">
      <h2 id="pay-title">You are buying {orderLabel(order).toLowerCase()}</h2>
      <p className="hm-co-rcpt__sum">
        Total <strong className="hm-co-rcpt__total">{total}</strong>
      </p>
      {everything ? <p>Every photo of you from this event, including any added later.</p> : null}
      {singles.length > 0 ? (
        <ul aria-label="Photos in this order" className="hm-co-rcpt__photos">
          {singles.map((item, index) => {
            const thumbnail = item.photoId ? thumbnails[item.photoId] : undefined;
            return (
              <li key={item.id}>
                {thumbnail ? (
                  <span className="hm-co-thumb">
                    {/* Short-lived signed links to watermarked thumbnails: no image optimizer. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={thumbnail}
                      alt={`Photo ${index + 1} of ${singles.length} in this order`}
                      loading="lazy"
                      decoding="async"
                      referrerPolicy="no-referrer"
                    />
                  </span>
                ) : (
                  <span className="hm-co-thumb hm-co-thumb--none">Photo {index + 1}</span>
                )}
              </li>
            );
          })}
        </ul>
      ) : null}
      <p className="hm-co-rcpt__ref">Order {order.orderReference}</p>
      <p className="hm-co-rcpt__note">Test payment: no money moves. The real payment page replaces this one later.</p>
      <div className="hm-co-rcpt__acts">
        <form action={pay}>
          <input type="hidden" name="orderId" value={order.id} />
          <input type="hidden" name="outcome" value="succeeded" />
          <button type="submit" className="hm-btn hm-btn--primary">Pay {total}</button>
        </form>
        <form action={pay}>
          <input type="hidden" name="orderId" value={order.id} />
          <input type="hidden" name="outcome" value="cancelled" />
          <button type="submit" className="hm-btn hm-btn--secondary">Cancel this order</button>
        </form>
        {back}
      </div>
      <p className="hm-co-rcpt__note">Changed your mind? Cancel this order, then choose again in your gallery.</p>
    </section>
  );
}
