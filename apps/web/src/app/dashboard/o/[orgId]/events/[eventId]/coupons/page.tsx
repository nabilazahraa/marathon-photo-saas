import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import type { SearchParams } from "../../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { formatDateTime } from "../../../../../../../components/format.ts";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import {
  COVERS,
  STATUS_LABEL,
  codeLine,
  couponStatus,
  couponUse,
  expiryLine,
  readiness,
  standing,
  standingLines,
  type Coupon,
  type PreviewPrice,
} from "../../../../../../../lib/coupons.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { readFlash } from "../../../../../../../lib/notices.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import type { Page, Price } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { createCoupon, setCouponActive } from "./actions.ts";
import { NewCoupon } from "./NewCoupon.tsx";
import "./coupons.css";

/** Selling and prices are extras here: one that can't be read leaves its line out, not the page. */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

const count = (n: number) => Math.max(0, n).toLocaleString("en-GB");
const pick = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

/**
 * P5-013: organizer coupons, for owners, admins and assigned billing staff (like prices).
 * P6-031, from the approved round 27 boards (StaffEventCoupons-p0e8, StaffEventCouponsNew-7x7g,
 * StaffEventCouponsStates-l2dm): the strip (coupons on, paid orders that used one, whether the
 * gallery and selling let runners use them), every coupon in a scroll pane, then New coupon
 * beside the money preview and How coupons work. The event layout draws the breadcrumb and
 * the "Coupons" heading.
 */
export default async function CouponsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const query = await searchParams;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const api = `/v1/organizer/events/${event.id}`;
  const [{ coupons }, payments, prices] = await Promise.all([
    load(client.get<{ coupons: Coupon[] }>(`${api}/coupons`)),
    optional(client.get<EventPayments>(`${api}/payments`)),
    optional(client.get<Page<Price>>(`${api}/pricing`)),
  ]);
  const eventBase = `/dashboard/o/${org.id}/events/${event.id}`;
  const base = `${eventBase}/coupons`;
  const now = Date.now();
  const flash = readFlash(query);
  // Errors from New coupon come back to the form (?form=new#new); others show at the top.
  const formError = pick(query.form) === "new" ? flash.error : null;
  const topError = formError ? null : flash.error;
  const added = parseUuid(pick(query.added));
  const s = standing(coupons);
  const lines = standingLines(s, coupons.length);
  const ready = readiness(event, payments);
  const readyHref = ready.link.page === "overview" ? eventBase : `${eventBase}/${ready.link.page}`;
  const previewPrices: PreviewPrice[] | null = prices
    ? prices.items.map((p) => ({ productKind: p.productKind, currency: p.currency, priceMinor: p.priceMinor }))
    : null;
  const when = (iso: string) => formatDateTime(iso, event.timezoneName);
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );

  return (
    <div className="hm hm-cp">
      <div className="hm-cp-head">
        <p className="hm-cp-lede">
          Codes runners type when they buy, for a percentage off. Fotosho’s 20% is taken on what they pay after the discount.
        </p>
        <a className="hm-cp-plain" href="#new">
          <svg className="hm-cp-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12" /></svg>
          New coupon
        </a>
      </div>

      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {topError ? <p className="flash error" role="alert">{topError}</p> : null}

      <section aria-labelledby="cp-stand-title">
        <h2 id="cp-stand-title" className="visually-hidden">Where coupons stand</h2>
        <ul className="hm-cp-stand">
          <li className="is-key">
            <span className="hm-cp-stand__n">{count(s.on)} on</span>
            <span className="hm-cp-stand__what">Coupons turned on</span>
            <span className="hm-cp-stand__then">{lines.onThen}</span>
          </li>
          <li>
            <span className="hm-cp-stand__n">{count(s.used)}</span>
            <span className="hm-cp-stand__what">Paid orders used a coupon</span>
            <span className="hm-cp-stand__then">{lines.usedThen}</span>
          </li>
          <li className="hm-cp-stand__proc">
            <p>
              <strong>{ready.lead}</strong> <span className={ready.ok ? undefined : "hm-cp-bad"}>{ready.text}</span>
            </p>
            <p><Link className="hm-link" href={readyHref} prefetch={false}>{ready.link.label}<LinkPending /></Link></p>
          </li>
        </ul>
      </section>

      <section className="hm-cp-sec" aria-labelledby="cp-list-title">
        <div>
          <h2 id="cp-list-title">Your coupons</h2>
          <p className="hm-cp-note">
            Newest first, up to 200. Used counts paid orders, refunded ones included. On each bar, dark is used and light is
            held by an unpaid order: for 30 minutes if checkout never starts, otherwise until the payment finishes or fails. A
            coupon can’t be edited or deleted: turn it off and make a new one.
          </p>
        </div>
        {coupons.length === 0 ? (
          <div className="hm-cp-empty">
            <h3>No coupons yet</h3>
            <p>Make one with New coupon. Runners type the code when they buy.</p>
          </div>
        ) : (
          <div className="hm-cp-pane" tabIndex={0} role="region" aria-label="Coupons, scrolls">
            <table className="hm-cp-tbl">
              <thead>
                <tr>
                  <th scope="col">Off</th>
                  <th scope="col">Coupon</th>
                  <th scope="col">Code</th>
                  <th scope="col">Used</th>
                  <th scope="col"><span className="visually-hidden">Status</span></th>
                </tr>
              </thead>
              <tbody>
                {coupons.map((coupon) => {
                  const status = couponStatus(coupon, now);
                  const use = couponUse(coupon);
                  return (
                    <tr key={coupon.id} className={coupon.id === added ? "is-fresh" : undefined}>
                      <td className="hm-cp-pct">
                        <span className="hm-cp-pct__n">{coupon.percentOff}%</span>
                        <span className="hm-cp-meta">off</span>
                      </td>
                      <td>
                        <strong className="hm-cp-name">{coupon.name}</strong>
                        <span className="hm-cp-meta">{COVERS[coupon.appliesTo]}</span>
                        <span className="hm-cp-meta">{expiryLine(coupon, now, when)}</span>
                      </td>
                      <td>
                        {coupon.kind === "shared" ? (
                          <>
                            <code className="hm-cp-code">{coupon.code}</code>
                            <span className="hm-cp-meta">{codeLine(coupon)}</span>
                          </>
                        ) : (
                          <>
                            <span className="hm-cp-count">{codeLine(coupon)}</span>
                            <a className="hm-link hm-cp-dl" href={`${base}/${coupon.id}/codes.csv`} download>
                              <svg className="hm-cp-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3v10M6 9l4 4 4-4M4 16h12" /></svg>
                              Download codes (CSV)<span className="visually-hidden">: {coupon.name}</span>
                            </a>
                          </>
                        )}
                      </td>
                      <td className="hm-cp-uses">
                        {use.bar ? (
                          <span className="hm-cp-bar" role="img" aria-label={use.bar.label}>
                            <span className="hm-cp-bar__h" style={{ width: `${use.bar.heldPct}%` }} />
                            <span className="hm-cp-bar__u" style={{ width: `${use.bar.usedPct}%` }} />
                          </span>
                        ) : null}
                        <span className="hm-cp-uses__t"><strong>{use.n}</strong>{use.text}</span>
                      </td>
                      <td className="hm-cp-act">
                        <span className={`hm-cp-tag hm-cp-tag--${status}`}>{STATUS_LABEL[status]}</span>
                        <form action={setCouponActive}>
                          {ids}
                          <input type="hidden" name="couponId" value={coupon.id} />
                          <input type="hidden" name="active" value={coupon.active ? "false" : "true"} />
                          <button type="submit" className="hm-cp-plain">
                            {coupon.active ? "Turn off" : "Turn on"}
                            <span className="visually-hidden">: {coupon.name}</span>
                          </button>
                        </form>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="hm-cp-sec hm-cp-new" id="new" aria-labelledby="cp-new-title">
        <h2 id="cp-new-title">New coupon</h2>
        {formError ? <p className="flash error" role="alert">{formError}</p> : null}
        <NewCoupon
          organizationId={org.id}
          eventId={event.id}
          timezoneName={event.timezoneName}
          prices={previewPrices}
          action={createCoupon}
        >
          <section className="hm-cp-how" aria-labelledby="cp-how-title">
            <h2 id="cp-how-title">How coupons work</h2>
            <dl className="hm-cp-key">
              <div><dt>Paid gallery only</dt><dd>Runners see the code box only when the gallery is Paid and selling is on.</dd></div>
              <div><dt>Once per runner</dt><dd>Each runner can use a coupon once. Codes ignore capitals, spaces and hyphens.</dd></div>
              <div><dt>Held while paying</dt><dd>An unpaid order holds its coupon use; it’s let go after 30 minutes if checkout never starts.</dd></div>
              <div><dt>Turning one off</dt><dd>Runners can no longer use it; orders already placed keep their discount.</dd></div>
              <div><dt>Fotosho’s 20%</dt><dd>Taken on what the runner pays after the discount. A 100% coupon takes no payment, so no fee.</dd></div>
              <div><dt>Refunds</dt><dd>An order that used a coupon is refunded in full, never line by line.</dd></div>
            </dl>
          </section>
        </NewCoupon>
      </section>
    </div>
  );
}
