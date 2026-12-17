import Link from "next/link";
import { LinkPending } from "../../../../../../../../../components/LinkPending.tsx";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../../../components/Flash.tsx";
import { formatDateTime } from "../../../../../../../../../components/format.ts";
import { ApiError } from "../../../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import {
  THUMBNAIL_BATCH_LIMIT,
  reviewPhotoHref,
  thumbnailUrls,
} from "../../../../../../../../../lib/photo-library.ts";
import {
  HOW_REFUNDS_WORK,
  PAYMENT_STATUS_LABELS,
  REFUND_STATUS_LABELS,
  canRefund,
  money,
  productLabel,
  refundPlan,
  refundPoints,
  type SalesOrderDetail,
} from "../../../../../../../../../lib/sales.ts";
import { renderFailure, requireEvent } from "../../../../../../../../../server/staff.ts";
import { requestRefund } from "../../actions.ts";
import { StatusTag } from "../../SalesFigures.tsx";
import "../../sales.css";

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
 * P6-030, from the approved round 26 boards (StaffEventSalesOrder-dvec and the states board):
 * the confirmation sits above the lines it lists, says what the runner loses and what it does
 * to the balance (as the API does it today), and the ticks stay locked until it is confirmed
 * or cancelled. The refund form, its fields and the server action are unchanged.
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
  // P6-014: one batch request; lines past the first THUMBNAIL_BATCH_LIMIT photos show without a picture.
  const thumbs = owner
    ? await thumbnailUrls(client, event.id, [...new Set(photoIds)].slice(0, THUMBNAIL_BATCH_LIMIT))
    : new Map<string, string>();
  const refundable = canRefund(order) && order.lines.some((line) => !line.refunded);
  const coupon = Boolean(order.couponName);
  const plan = typeof query.refund === "string" ? refundPlan(order, query.refund, many(query, "line")) : null;
  const planLines = plan ? order.lines.filter((line) => plan.lineIds.includes(line.id)) : [];
  const runnerName = order.runner.displayName || "Name not given";
  const ticks = refundable && !coupon;
  // A coupon made the order free: nothing was paid, so nothing can be refunded.
  const freeByCoupon = coupon && order.totalMinor === "0" && (order.status === "paid" || order.status === "partially_refunded");
  // A failed refund frees its lines again (the API counts only requested, pending and succeeded refunds).
  const retry = refundable && order.refunds.some((refund) => refund.status === "failed" && refund.orderItemIds.some((id) => order.lines.some((line) => line.id === id && !line.refunded)));
  const lineCount = (n: number) => (n === 1 ? "this line" : `these ${n} lines`);

  return (
    <div className="hm hm-sales hm-sales--order">
      <div className="hm-sales-ohead">
        <Link className="hm-sales-backl" href={base}>
          <svg className="hm-sales-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5" /></svg>
          All orders
          <LinkPending />
        </Link>
        <div className="hm-sales-rhead">
          <h2>Order {order.orderReference}</h2>
          <StatusTag status={order.status} big />
          <p className="hm-sales-lede">
            Placed {formatDateTime(order.createdAt, timeZone)}
            {order.paidAt ? `, paid ${formatDateTime(order.paidAt, timeZone)}` : ""}.
          </p>
        </div>
      </div>
      <Flash params={query} />

      <div className="hm-sales-rv">
        <div className="hm-sales-rv__main">
          <section className="hm-sales-sec" aria-labelledby="buyer-title">
            <div className="hm-sales-sec__head">
              <h3 id="buyer-title">Bought by</h3>
            </div>
            <dl className="hm-sales-bfacts">
              <div>
                <dt>Runner</dt>
                <dd>{runnerName}</dd>
              </div>
              <div>
                <dt>Bib</dt>
                <dd>{order.runner.bibNumber}</dd>
              </div>
              {order.runner.email ? (
                <div>
                  <dt>Email</dt>
                  <dd>{order.runner.email}</dd>
                </div>
              ) : null}
              <div>
                <dt>Paid</dt>
                <dd>
                  {money(order.totalMinor, order.currency)}
                  {order.refundedMinor !== "0" ? ` (${money(order.refundedMinor, order.currency)} refunded)` : ""}
                </dd>
              </div>
              {coupon ? (
                <div>
                  <dt>Coupon</dt>
                  <dd>
                    {order.couponName} ({order.couponPercentOff}% off, {money(order.discountMinor, order.currency)} discount)
                  </dd>
                </div>
              ) : null}
            </dl>
          </section>

          {plan ? (
            <section className="hm-sales-rconf" aria-labelledby="confirm-title">
              <h3 id="confirm-title">Refund {money(plan.amountMinor, order.currency)}?</h3>
              <p>
                To {order.runner.displayName ? `${order.runner.displayName} (bib ${order.runner.bibNumber})` : `the runner with bib ${order.runner.bibNumber}`}, for{" "}
                {lineCount(planLines.length)}:
              </p>
              <ol className="hm-sales-rconf__lines">
                {planLines.map((line) => (
                  <li key={line.id}>
                    <span>{productLabel(line.productKind)}</span>
                    <span>{money(line.unitPriceMinor, order.currency)}</span>
                  </li>
                ))}
              </ol>
              <ul className="hm-sales-rconf__points">
                {refundPoints(order, plan).map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
              <form action={requestRefund} className="hm-sales-psave">
                <input type="hidden" name="organizationId" value={org.id} />
                <input type="hidden" name="eventId" value={event.id} />
                <input type="hidden" name="orderId" value={order.id} />
                <input type="hidden" name="scope" value={plan.kind} />
                {plan.lineIds.map((id) => (
                  <input key={id} type="hidden" name="orderItemId" value={id} />
                ))}
                <button type="submit" className="hm-sales-danger">
                  Refund {money(plan.amountMinor, order.currency)}
                </button>
                <Link className="hm-sales-btn" href={self}>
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

          <section className="hm-sales-sec" aria-labelledby="lines-title">
            <div className="hm-sales-sec__head">
              <div>
                <h3 id="lines-title">What was bought</h3>
                {ticks && !plan ? <p className="hm-sales-note">Tick lines to refund some of them, or refund all that remain.</p> : null}
              </div>
            </div>
            <form method="get" action={self}>
              <ul className={`hm-sales-olines${ticks ? " hm-sales-olines--tick" : ""}${owner ? " hm-sales-olines--thumb" : ""}`}>
                {order.lines.map((line) => {
                  const thumb = line.photoId ? thumbs.get(line.photoId) : undefined;
                  const ticked = plan ? plan.lineIds.includes(line.id) : false;
                  const label = `Choose this ${productLabel(line.productKind).toLowerCase()}, ${money(line.unitPriceMinor, order.currency)}, to refund`;
                  return (
                    <li key={line.id} className={`hm-sales-oline${ticked ? " is-ticked" : ""}${line.refunded ? " is-off" : ""}`}>
                      {ticks ? (
                        <label className="hm-sales-oline__tick">
                          <input
                            type="checkbox"
                            name="line"
                            value={line.id}
                            // Locked while a refund waits for confirmation: confirm or cancel it first.
                            disabled={line.refunded || Boolean(plan)}
                            defaultChecked={plan ? ticked : many(query, "line").includes(line.id)}
                            aria-label={label}
                          />
                        </label>
                      ) : null}
                      {owner ? (
                        line.photoId ? (
                          <a className="hm-sales-thumb" href={reviewPhotoHref(org.id, event.id, line.photoId, "watermarked_preview")} target="_blank" rel="noreferrer">
                            {thumb ? (
                              // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
                              <img src={thumb} alt="Purchased photo" referrerPolicy="no-referrer" />
                            ) : (
                              <span>Open photo</span>
                            )}
                          </a>
                        ) : (
                          <span className="hm-sales-thumb is-empty"><span>Every photo of the runner</span></span>
                        )
                      ) : null}
                      <div className="hm-sales-oline__what">
                        <strong>{productLabel(line.productKind)}</strong>
                        {line.refunded ? <span className="hm-sales-tag hm-sales-tag--off">Refunded or requested</span> : <span className="hm-sales-muted">Not refunded</span>}
                      </div>
                      <span className="hm-sales-oline__p">{money(line.unitPriceMinor, order.currency)}</span>
                    </li>
                  );
                })}
              </ul>
              {plan ? (
                <p className="hm-sales-note">Confirm or cancel the refund above to change which lines are ticked.</p>
              ) : refundable ? (
                coupon ? (
                  <p className="hm-sales-psave">
                    <button type="submit" name="refund" value="all" className="hm-sales-btn">
                      Refund in full…
                    </button>
                    <span>Orders that used a coupon are refunded in full, for the amount paid.</span>
                  </p>
                ) : (
                  <p className="hm-sales-psave">
                    <button type="submit" name="refund" value="selected" className="hm-sales-btn">
                      Refund ticked lines…
                    </button>
                    <button type="submit" name="refund" value="all" className="hm-sales-btn">
                      Refund all remaining lines…
                    </button>
                  </p>
                )
              ) : freeByCoupon ? (
                <p className="hm-sales-note">This order can’t be refunded: a coupon made it free, so no payment was taken.</p>
              ) : null}
            </form>
          </section>

          <section className="hm-sales-part" aria-labelledby="payments-title">
            <h3 id="payments-title">Payments</h3>
            {order.payments.length === 0 ? (
              <p className="hm-sales-note">{order.totalMinor === "0" ? "No payment was needed." : "The runner has not started paying."}</p>
            ) : (
              <div className="hm-sales-twrap">
                <table className="hm-sales-tbl hm-sales-tbl--pay">
                  <thead>
                    <tr>
                      <th scope="col">Started</th>
                      <th scope="col">Status</th>
                      <th scope="col" className="hm-sales-num">Amount</th>
                      <th scope="col" className="hm-sales-num">Received</th>
                    </tr>
                  </thead>
                  <tbody>
                    {order.payments.map((payment, i) => (
                      <tr key={`${payment.createdAt}-${i}`}>
                        <td>{formatDateTime(payment.createdAt, timeZone)}</td>
                        <td>{PAYMENT_STATUS_LABELS[payment.status] ?? payment.status}</td>
                        <td className="hm-sales-num">{money(payment.amountMinor, payment.currency)}</td>
                        <td className="hm-sales-num">{money(payment.capturedMinor, payment.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="hm-sales-part" aria-labelledby="refunds-title">
            <h3 id="refunds-title">Refunds</h3>
            {order.refunds.length === 0 ? (
              <p className="hm-sales-note">No refunds.</p>
            ) : (
              <div className="hm-sales-twrap">
                <table className="hm-sales-tbl">
                  <thead>
                    <tr>
                      <th scope="col">Requested</th>
                      <th scope="col">Status</th>
                      <th scope="col" className="hm-sales-num">Amount</th>
                      <th scope="col" className="hm-sales-num">Lines</th>
                    </tr>
                  </thead>
                  <tbody>
                    {order.refunds.map((refund) => (
                      <tr key={refund.id}>
                        <td>{formatDateTime(refund.createdAt, timeZone)}</td>
                        <td>{REFUND_STATUS_LABELS[refund.status] ?? refund.status}</td>
                        <td className="hm-sales-num">{money(refund.amountMinor, refund.currency)}</td>
                        <td className="hm-sales-num">{refund.orderItemIds.length}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {retry ? <p className="hm-sales-note">A failed refund’s lines can be refunded again.</p> : null}
          </section>
        </div>

        <aside className="hm-sales-side" aria-labelledby="how-title">
          <h3 id="how-title">How refunds work</h3>
          <dl className="hm-sales-key">
            {HOW_REFUNDS_WORK.map(([term, words]) => (
              <div key={term}>
                <dt>{term}</dt>
                <dd>{words}</dd>
              </div>
            ))}
          </dl>
        </aside>
      </div>
    </div>
  );
}
