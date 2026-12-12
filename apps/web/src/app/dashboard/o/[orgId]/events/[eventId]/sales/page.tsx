import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatMinor } from "../../../../../../../components/format.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import { requestRefund, setSelling } from "./actions.ts";

interface Refund { id: string; status: string; amountMinor: string; currency: string; orderItemIds: string[] }
interface SalesOrder {
  id: string;
  orderReference: string;
  bibNumber: string;
  status: string;
  currency: string;
  totalMinor: string;
  refundedMinor: string;
  itemCount: number;
  createdAt: string;
  refunds: Refund[];
  lines: Array<{ id: string; productKind: "single_photo" | "all_event_photos"; unitPriceMinor: string; refunded: boolean }>;
  /** P5-013: the coupon used; totalMinor is what was paid. */
  couponName?: string | null;
  couponPercentOff?: number | null;
  discountMinor?: string;
}
interface Sales {
  totals: Array<{ currency: string; paidOrders: number; grossMinor: string; refundedMinor: string; netMinor: string }>;
  orders: SalesOrder[];
  ordersTruncated: boolean;
  platformUsage: { acceptedPhotos: number };
}

const STATUS: Record<string, string> = {
  pending: "Not paid",
  paid: "Paid",
  failed: "Payment failed",
  cancelled: "Cancelled",
  refunded: "Refunded",
  partially_refunded: "Partly refunded",
};

/** P5-003: sales for owners, admins and assigned billing staff only (FR-PAY-07). */
export default async function SalesPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const sales = await load(client.get<Sales>(`/v1/organizer/events/${event.id}/orders`));
  const selling = await load(client.get<EventPayments>(`/v1/organizer/events/${event.id}/payments`));
  return (
    <>
      <Flash params={await searchParams} />
      <section className="card" aria-labelledby="selling-title">
        <h2 id="selling-title" style={{ marginTop: 0 }}>Selling</h2>
        <p>
          {selling.enabled
            ? `Selling is on (${selling.currency}). Runners pay Marathon Photo, and every sale is added to your balance; we pay you out by bank transfer.`
            : "Selling is off. Turn it on to let runners buy photos. Payments are collected by Marathon Photo and paid out to you."}
        </p>
        {!selling.providerReady ? (
          <p className="muted">Payments are not set up on this server yet, so selling cannot be turned on.</p>
        ) : null}
        <form className="field-row" action={setSelling}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          {selling.enabled ? (
            <>
              <input type="hidden" name="enabled" value="false" />
              <button type="submit" className="secondary">Turn selling off</button>
            </>
          ) : (
            <>
              <input type="hidden" name="enabled" value="true" />
              <label className="narrow-field">
                Currency
                <input name="currency" required maxLength={3} pattern="[A-Za-z]{3}" defaultValue={selling.currency ?? "PKR"} />
              </label>
              <button type="submit" disabled={!selling.providerReady}>Turn selling on</button>
            </>
          )}
        </form>
        <p className="hint"><a href={`/dashboard/o/${org.id}/payouts`}>See your balance and payouts</a></p>
      </section>
      <h2 style={{ marginTop: 0 }}>Sales</h2>
      {sales.totals.length === 0 ? (
        <p className="muted">No paid orders yet.</p>
      ) : (
        <table>
          <caption className="section-note">Your sales. Refunds count once the payment provider confirms them.</caption>
          <thead>
            <tr><th scope="col">Currency</th><th scope="col">Paid orders</th><th scope="col">Gross</th><th scope="col">Refunded</th><th scope="col">Net</th></tr>
          </thead>
          <tbody>
            {sales.totals.map((total) => (
              <tr key={total.currency}>
                <td>{total.currency}</td>
                <td>{total.paidOrders}</td>
                <td>{formatMinor(total.grossMinor, total.currency)}</td>
                <td>{formatMinor(total.refundedMinor, total.currency)}</td>
                <td>{formatMinor(total.netMinor, total.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <section aria-labelledby="usage-title">
        <h3 id="usage-title">Platform usage</h3>
        <p>
          {sales.platformUsage.acceptedPhotos} photos counted for this event. Platform usage is billed separately
          from your sales.
        </p>
      </section>
      <section aria-labelledby="orders-title">
        <h3 id="orders-title">Orders</h3>
        {sales.orders.length === 0 ? <p className="muted">No orders yet.</p> : null}
        {sales.ordersTruncated ? (
          <p className="muted">Showing the {sales.orders.length} most recent orders. Totals above include every order.</p>
        ) : null}
        {sales.orders.map((order) => {
          // P5-013: a coupon order is refunded whole, and one a coupon made free took no payment.
          const coupon = Boolean(order.couponName);
          const refundable = (order.status === "paid" || order.status === "partially_refunded") && !(coupon && order.totalMinor === "0");
          return (
            <article key={order.id} className="card">
              <h4 style={{ margin: 0, overflowWrap: "anywhere" }}>
                Order {order.orderReference} · bib {order.bibNumber}
              </h4>
              <p>
                {STATUS[order.status] ?? order.status}: {formatMinor(order.totalMinor, order.currency)}
                {order.refundedMinor !== "0" ? ` (refunded ${formatMinor(order.refundedMinor, order.currency)})` : ""}
                {` · ${order.itemCount} ${order.itemCount === 1 ? "line" : "lines"}`}
                {coupon ? ` · coupon ${order.couponName} (${order.couponPercentOff}% off, ${formatMinor(order.discountMinor ?? "0", order.currency)} discount)` : ""}
              </p>
              {order.refunds.length > 0 ? (
                <ul>
                  {order.refunds.map((refund) => (
                    <li key={refund.id}>
                      Refund {formatMinor(refund.amountMinor, refund.currency)}: {refund.status}
                    </li>
                  ))}
                </ul>
              ) : null}
              {refundable && coupon ? (
                <form action={requestRefund}>
                  <input type="hidden" name="organizationId" value={org.id} />
                  <input type="hidden" name="eventId" value={event.id} />
                  <input type="hidden" name="orderId" value={order.id} />
                  <p className="hint">Orders that used a coupon are refunded in full, for the amount paid.</p>
                  <button type="submit" name="scope" value="all" className="secondary" aria-label={`Refund order ${order.orderReference} in full`}>
                    Refund in full ({formatMinor(order.totalMinor, order.currency)})
                  </button>
                </form>
              ) : refundable ? (
                <form action={requestRefund}>
                  <input type="hidden" name="organizationId" value={org.id} />
                  <input type="hidden" name="eventId" value={event.id} />
                  <input type="hidden" name="orderId" value={order.id} />
                  <fieldset>
                    <legend>Lines to refund</legend>
                    {order.lines.map((line) => (
                      <label key={line.id}>
                        <input type="checkbox" name="orderItemId" value={line.id} disabled={line.refunded} />{" "}
                        {line.productKind === "all_event_photos" ? "All event photos" : "Single photo"}{" "}
                        {formatMinor(line.unitPriceMinor, order.currency)}
                        {line.refunded ? " (refunded)" : ""}
                      </label>
                    ))}
                  </fieldset>
                  <button type="submit" name="scope" value="selected" aria-label={`Refund ticked lines of order ${order.orderReference}`}>
                    Refund ticked lines
                  </button>{" "}
                  <button type="submit" name="scope" value="all" className="secondary" aria-label={`Refund every remaining line of order ${order.orderReference}`}>
                    Refund all remaining lines
                  </button>
                </form>
              ) : null}
            </article>
          );
        })}
      </section>
    </>
  );
}
