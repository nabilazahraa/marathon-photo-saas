import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import { formatMinor } from "../../../../../components/format.ts";
import { OrderApiError, parseUuidValue, type Order } from "../../../../../lib/orders.ts";
import { participantOrdersClient } from "../../../../../server/participant-orders.ts";
import { payTestOrder } from "../../actions.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Payment · Marathon Photo", robots: { index: false } };

/** P5-005 test payment page. Stands in for the payment gateway (Easypaisa after the demo)
 * on test and flagged development stacks; no money moves. The order is paid only when the
 * API's verified webhook path confirms it. */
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
  return (
    <>
      <PublicHeader />
      <main className="directory-main" id="main-content" style={{ maxWidth: 560, padding: "32px 16px" }}>
        <h1>Payment</h1>
        {!order ? (
          <>
            <p>This order is not available. Sign in again or go back to your orders.</p>
            <Link className="button" href="/participant/orders">Your orders</Link>
          </>
        ) : order.state !== "awaiting_payment" ? (
          <>
            <p>This order does not need payment now.</p>
            <Link className="button" href="/participant/orders">Your orders</Link>
          </>
        ) : (
          <section className="card" aria-labelledby="pay-title">
            <h2 id="pay-title" style={{ marginTop: 0 }}>Order {order.orderReference}</h2>
            <p>
              {order.items.length} {order.items.length === 1 ? "item" : "items"} · <strong>{formatMinor(order.totalMinor, order.currency)}</strong>
            </p>
            <p className="muted">Test payment: no money moves. The real payment page replaces this one later.</p>
            <div className="actions">
              <form action={payTestOrder}>
                <input type="hidden" name="orderId" value={order.id} />
                <input type="hidden" name="outcome" value="succeeded" />
                <button type="submit">Pay {formatMinor(order.totalMinor, order.currency)}</button>
              </form>
              <form action={payTestOrder}>
                <input type="hidden" name="orderId" value={order.id} />
                <input type="hidden" name="outcome" value="cancelled" />
                <button type="submit" className="secondary">Cancel</button>
              </form>
            </div>
          </section>
        )}
      </main>
      <PublicFooter />
    </>
  );
}
