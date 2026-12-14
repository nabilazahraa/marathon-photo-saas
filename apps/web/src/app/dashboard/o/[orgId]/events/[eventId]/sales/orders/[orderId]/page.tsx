import Link from "next/link";
import { LinkPending } from "../../../../../../../../../components/LinkPending.tsx";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../../../components/Flash.tsx";
import { formatDateTime, formatMinor } from "../../../../../../../../../components/format.ts";
import { ApiError, type ApiClient } from "../../../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import {
  busyRetrier,
  reviewPhotoHref,
  safeImageUrl,
  thumbnailPath,
  type PreviewUrl,
} from "../../../../../../../../../lib/photo-library.ts";
import {
  PAYMENT_STATUS_LABELS,
  REFUND_STATUS_LABELS,
  canRefund,
  orderStatusLabel,
  orderStatusTone,
  productLabel,
  refundPlan,
  type SalesOrderDetail,
} from "../../../../../../../../../lib/sales.ts";
import { renderFailure, requireEvent } from "../../../../../../../../../server/staff.ts";
import { requestRefund } from "../../actions.ts";

/** Thumbnails are minted one at a time (each holds a staff admission slot); at most this many. */
const THUMBNAIL_LIMIT = 24;

async function thumbnails(client: ApiClient, eventId: string, photoIds: string[]): Promise<Map<string, string>> {
  const retryBusy = busyRetrier();
  const found = new Map<string, string>();
  for (const photoId of photoIds.slice(0, THUMBNAIL_LIMIT)) {
    try {
      const url = safeImageUrl((await retryBusy(() => client.get<PreviewUrl>(thumbnailPath(eventId, photoId)))).url);
      if (url) found.set(photoId, url);
    } catch {
      // Not processed, deleted or unavailable: the line still shows without a picture.
    }
  }
  return found;
}

function many(params: SearchParams, name: string): string[] {
  const value = params[name];
  return (Array.isArray(value) ? value : value ? [value] : []).slice(0, 100);
}

/**
 * P5-014: one order. Who bought it, what each line was, its payments and refunds. A refund is
 * chosen here, shown again with its amount for confirmation, and only then requested through
 * the P5-003 refund route; the order changes once the payment provider confirms it. Photo
 * thumbnails need review capability (owners and admins); billing members see the lines
 * without pictures, and no runner email.
 */
export default async function OrderPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string; orderId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId, orderId: rawOrder } = await params;
  const query = await searchParams;
  const orderId = parseUuid(rawOrder);
  if (!orderId) notFound();
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  let order: SalesOrderDetail;
  try {
    order = await client.get<SalesOrderDetail>(`/v1/organizer/events/${event.id}/sales/orders/${orderId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    renderFailure(error);
  }
  const base = `/dashboard/o/${org.id}/events/${event.id}/sales`;
  const self = `${base}/orders/${order.id}`;
  const timeZone = event.timezoneName;
  const owner = org.role === "owner" || org.role === "admin";
  const photoIds = order.lines.map((line) => line.photoId).filter((id): id is string => Boolean(id));
  const thumbs = owner ? await thumbnails(client, event.id, [...new Set(photoIds)]) : new Map<string, string>();
  const refundable = canRefund(order) && order.lines.some((line) => !line.refunded);
  const coupon = Boolean(order.couponName);
  const plan = typeof query.refund === "string" ? refundPlan(order, query.refund, many(query, "line")) : null;
  const planLines = plan ? order.lines.filter((line) => plan.lineIds.includes(line.id)) : [];
  const runnerName = order.runner.displayName || "Name not given";
  return (
    <>
      <p style={{ marginTop: 0 }}>
        <Link href={base}>← All orders</Link>
      </p>
      <Flash params={query} />
      <header className="workspace-heading" style={{ alignItems: "flex-start" }}>
        <div>
          <h2 style={{ margin: 0, overflowWrap: "anywhere" }}>Order {order.orderReference}</h2>
          <p>
            Placed {formatDateTime(order.createdAt, timeZone)}
            {order.paidAt ? ` · paid ${formatDateTime(order.paidAt, timeZone)}` : ""}
          </p>
        </div>
        <span className={`badge ${orderStatusTone(order.status)}`}>{orderStatusLabel(order.status)}</span>
      </header>

      <section className="card" aria-labelledby="buyer-title">
        <h3 id="buyer-title" style={{ marginTop: 0 }}>Bought by</h3>
        <dl className="facts">
          <div>
            <dt className="hint">Runner</dt>
            <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{runnerName}</dd>
          </div>
          <div>
            <dt className="hint">Bib</dt>
            <dd style={{ margin: 0 }}>{order.runner.bibNumber}</dd>
          </div>
          {order.runner.email ? (
            <div>
              <dt className="hint">Email</dt>
              <dd style={{ margin: 0, overflowWrap: "anywhere" }}>{order.runner.email}</dd>
            </div>
          ) : null}
          <div>
            <dt className="hint">Paid</dt>
            <dd style={{ margin: 0 }}>
              {formatMinor(order.totalMinor, order.currency)}
              {order.refundedMinor !== "0" ? ` (${formatMinor(order.refundedMinor, order.currency)} refunded)` : ""}
            </dd>
          </div>
          {coupon ? (
            <div>
              <dt className="hint">Coupon</dt>
              <dd style={{ margin: 0, overflowWrap: "anywhere" }}>
                {order.couponName} ({order.couponPercentOff}% off, {formatMinor(order.discountMinor, order.currency)} discount)
              </dd>
            </div>
          ) : null}
        </dl>
      </section>

      {plan ? (
        <section className="card refund-confirm" aria-labelledby="confirm-title">
          <h3 id="confirm-title">Confirm the refund</h3>
          <p>
            Refund <strong>{formatMinor(plan.amountMinor, order.currency)}</strong> to {order.runner.displayName ? `${order.runner.displayName} (bib ${order.runner.bibNumber})` : `the runner with bib ${order.runner.bibNumber}`} for{" "}
            {plan.kind === "all" ? "every line not yet refunded" : `${planLines.length} ${planLines.length === 1 ? "line" : "lines"}`}:
          </p>
          <ul>
            {planLines.map((line) => (
              <li key={line.id}>
                {productLabel(line.productKind)} · {formatMinor(line.unitPriceMinor, order.currency)}
              </li>
            ))}
          </ul>
          <p className="hint">
            {coupon ? "This order used a coupon, so it is refunded in full, for what was paid. " : ""}
            The runner loses access to these photos once the payment provider confirms the refund. This cannot be undone.
          </p>
          <form action={requestRefund} className="field-row">
            <input type="hidden" name="organizationId" value={org.id} />
            <input type="hidden" name="eventId" value={event.id} />
            <input type="hidden" name="orderId" value={order.id} />
            <input type="hidden" name="scope" value={plan.kind} />
            {plan.lineIds.map((id) => (
              <input key={id} type="hidden" name="orderItemId" value={id} />
            ))}
            <button type="submit" className="danger">
              Refund {formatMinor(plan.amountMinor, order.currency)}
            </button>
            <Link className="button button-outline" href={self}>
              Cancel
              <LinkPending />
            </Link>
          </form>
        </section>
      ) : typeof query.refund === "string" ? (
        <p className="flash error" role="alert">
          {query.refund === "selected" ? "Tick at least one line that has not been refunded." : "This order cannot be refunded."}
        </p>
      ) : null}

      <section aria-labelledby="lines-title">
        <h3 id="lines-title">What was bought</h3>
        <form method="get" action={self}>
          <div className="table-wrap">
            <table className="order-lines">
              <thead>
                <tr>
                  {refundable && !coupon ? <th scope="col"><span className="visually-hidden">Choose</span></th> : null}
                  <th scope="col">Photo</th>
                  <th scope="col">Item</th>
                  <th scope="col" className="num">Price</th>
                  <th scope="col">Refund</th>
                </tr>
              </thead>
              <tbody>
                {order.lines.map((line) => {
                  const thumb = line.photoId ? thumbs.get(line.photoId) : undefined;
                  return (
                    <tr key={line.id}>
                      {refundable && !coupon ? (
                        <td>
                          <input
                            type="checkbox"
                            name="line"
                            value={line.id}
                            disabled={line.refunded}
                            defaultChecked={many(query, "line").includes(line.id)}
                            aria-label={`Choose ${productLabel(line.productKind)} ${formatMinor(line.unitPriceMinor, order.currency)} to refund`}
                          />
                        </td>
                      ) : null}
                      <td>
                        {line.photoId && owner ? (
                          <a href={reviewPhotoHref(org.id, event.id, line.photoId, "watermarked_preview")} target="_blank" rel="noreferrer">
                            {thumb ? (
                              // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
                              <img className="line-thumb" src={thumb} alt="Purchased photo" referrerPolicy="no-referrer" />
                            ) : (
                              <span className="line-thumb empty">Open photo</span>
                            )}
                          </a>
                        ) : line.photoId ? (
                          <span className="muted">Single photo</span>
                        ) : (
                          <span className="muted">Every photo of the runner</span>
                        )}
                      </td>
                      <td>{productLabel(line.productKind)}</td>
                      <td className="num">{formatMinor(line.unitPriceMinor, order.currency)}</td>
                      <td>{line.refunded ? <span className="badge off">Refunded or requested</span> : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {refundable ? (
            coupon ? (
              <p className="field-row">
                <span className="hint" style={{ flex: "1 1 260px" }}>Orders that used a coupon are refunded in full, for the amount paid.</span>
                <button type="submit" name="refund" value="all" className="secondary">
                  Refund in full…
                </button>
              </p>
            ) : (
              <p className="field-row">
                <button type="submit" name="refund" value="selected" className="secondary">
                  Refund ticked lines…
                </button>
                <button type="submit" name="refund" value="all" className="secondary">
                  Refund all remaining lines…
                </button>
              </p>
            )
          ) : null}
        </form>
      </section>

      <section aria-labelledby="payments-title">
        <h3 id="payments-title">Payments</h3>
        {order.payments.length === 0 ? (
          <p className="muted">{order.totalMinor === "0" ? "No payment was needed." : "The runner has not started paying."}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Started</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="num">Amount</th>
                  <th scope="col" className="num">Received</th>
                </tr>
              </thead>
              <tbody>
                {order.payments.map((payment, i) => (
                  <tr key={`${payment.createdAt}-${i}`}>
                    <td>{formatDateTime(payment.createdAt, timeZone)}</td>
                    <td>{PAYMENT_STATUS_LABELS[payment.status] ?? payment.status}</td>
                    <td className="num">{formatMinor(payment.amountMinor, payment.currency)}</td>
                    <td className="num">{formatMinor(payment.capturedMinor, payment.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="refunds-title">
        <h3 id="refunds-title">Refunds</h3>
        {order.refunds.length === 0 ? (
          <p className="muted">No refunds.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Requested</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="num">Amount</th>
                  <th scope="col" className="num">Lines</th>
                </tr>
              </thead>
              <tbody>
                {order.refunds.map((refund) => (
                  <tr key={refund.id}>
                    <td>{formatDateTime(refund.createdAt, timeZone)}</td>
                    <td>{REFUND_STATUS_LABELS[refund.status] ?? refund.status}</td>
                    <td className="num">{formatMinor(refund.amountMinor, refund.currency)}</td>
                    <td className="num">{refund.orderItemIds.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
