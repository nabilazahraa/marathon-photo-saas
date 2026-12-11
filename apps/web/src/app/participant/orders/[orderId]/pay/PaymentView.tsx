import { formatMinor } from "../../../../../components/format.ts";
import { orderLabel } from "../../../../../lib/gallery-shop.ts";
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
 * total, Pay and a way back. The page itself is the P5-005 test payment page. */
export function PaymentView({ order, thumbnails, galleryHref, pay }: PaymentViewProps) {
  const back = galleryHref ? (
    <a className="button button-outline" href={galleryHref}>← Back to your photos</a>
  ) : (
    <a className="button button-outline" href="/participant/orders">Your orders</a>
  );
  if (!order) {
    return (
      <>
        <p>This order is not available. Sign in again or go back to your photos.</p>
        {back}
      </>
    );
  }
  if (order.state !== "awaiting_payment") {
    return (
      <>
        <p>This order does not need payment now.</p>
        {back}
      </>
    );
  }
  const singles = order.items.filter((item) => item.productKind === "single_photo" && item.photoId);
  const everything = order.items.some((item) => item.productKind === "all_event_photos");
  const total = formatMinor(order.totalMinor, order.currency);
  return (
    <>
      <p>{back}</p>
      <section className="card" aria-labelledby="pay-title">
        <h2 id="pay-title" style={{ marginTop: 0 }}>You are buying {orderLabel(order).toLowerCase()}</h2>
        {everything ? <p>Every photo of you from this event, including any added later.</p> : null}
        {singles.length > 0 ? (
          <ul
            aria-label="Photos in this order"
            style={{ listStyle: "none", padding: 0, margin: "0 0 16px", display: "grid", gap: "8px", gridTemplateColumns: "repeat(auto-fill, minmax(96px, 1fr))" }}
          >
            {singles.map((item, index) => {
              const thumbnail = item.photoId ? thumbnails[item.photoId] : undefined;
              return (
                <li key={item.id}>
                  {thumbnail ? (
                    // Short-lived signed links to watermarked thumbnails: no image optimizer.
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={thumbnail}
                      alt={`Photo ${index + 1} of ${singles.length} in this order`}
                      loading="lazy"
                      decoding="async"
                      referrerPolicy="no-referrer"
                      style={{ display: "block", width: "100%", aspectRatio: "3 / 2", objectFit: "cover", borderRadius: "6px" }}
                    />
                  ) : (
                    <span className="muted">Photo {index + 1}</span>
                  )}
                </li>
              );
            })}
          </ul>
        ) : null}
        <p>
          Total: <strong>{total}</strong> · Order {order.orderReference}
        </p>
        <p className="muted">Test payment: no money moves. The real payment page replaces this one later.</p>
        <div className="actions">
          <form action={pay}>
            <input type="hidden" name="orderId" value={order.id} />
            <input type="hidden" name="outcome" value="succeeded" />
            <button type="submit">Pay {total}</button>
          </form>
          <form action={pay}>
            <input type="hidden" name="orderId" value={order.id} />
            <input type="hidden" name="outcome" value="cancelled" />
            <button type="submit" className="secondary">Cancel this order</button>
          </form>
        </div>
        <p className="section-note" style={{ marginTop: 16, marginBottom: 0 }}>
          To choose different photos, cancel this order first. Until it is paid or cancelled, its photos cannot go into another order.
        </p>
      </section>
    </>
  );
}
