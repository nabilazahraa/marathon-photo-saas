import type { CSSProperties } from "react";
import {
  count,
  minusMoney,
  money,
  orderStatusLabel,
  orderStatusTone,
  ordersWord,
  percent,
  periodBars,
  periodTitle,
  type SalesCouponSummary,
  type SalesCurrencySummary,
} from "../../../../../../../lib/sales.ts";

const TAG = { ok: "hm-sales-tag--ok", warn: "hm-sales-tag--wait", off: "hm-sales-tag--off", bad: "hm-sales-tag--bad" } as const;

/** An order status as the board's tag: Paid in ink, Not paid outlined red, Payment failed red. */
export function StatusTag({ status, big = false }: { status: string; big?: boolean }) {
  return <span className={`hm-sales-tag ${TAG[orderStatusTone(status)]}${big ? " hm-sales-tag--big" : ""}`}>{orderStatusLabel(status)}</span>;
}

/**
 * P6-030 (round 26, StaffEventSales-fh4i): one currency's sales for the chosen range. The
 * ledger runs from what runners paid to net sales, beside the sales bars; then the three
 * figures, what sold and the coupons used. Every amount is the API's own (P5-014 summary). The
 * board's "Fotosho’s fee, 20%" and "Yours" rows are not shown: the API does not work them out
 * yet, and how the fee is rounded is still open with the owner, so the 20% rule is said in
 * words instead, as the round 16 overview does.
 */
export function MoneySection({
  summary,
  coupons,
  from,
  to,
}: {
  summary: SalesCurrencySummary;
  coupons: SalesCouponSummary[];
  from: string | null;
  to: string | null;
}) {
  const cur = summary.currency;
  const { size, bars, many, highest } = periodBars(summary.days, from, to);
  const photo = BigInt(summary.photoListMinor);
  const pack = BigInt(summary.packageListMinor);
  const whole = photo + pack;
  // The two shares always add up to 100.
  const photoShare = percent(photo, whole) ?? 0;
  const packShare = whole > 0n ? 100 - photoShare : 0;
  const used = coupons.filter((coupon) => coupon.currency === cur);
  const first = bars[0];
  const last = bars.at(-1);
  return (
    <section className="hm-sales-money" aria-labelledby={`money-${cur}`}>
      <h3 id={`money-${cur}`} className="hm-sales-money__h">In {cur}</h3>
      <div className="hm-sales-money__top">
        <div className="hm-sales-books">
          <dl className="hm-sales-terms">
            <div>
              <dt>Paid by runners, {ordersWord(summary.paidOrders)}</dt>
              <dd>{money(summary.salesMinor, cur)}</dd>
            </div>
            <div>
              <dt>Refunded</dt>
              <dd>{minusMoney(summary.refundedMinor, cur)}</dd>
            </div>
            <div className="hm-sales-terms__total">
              <dt>Net sales</dt>
              <dd>{money(summary.netMinor, cur)}</dd>
            </div>
          </dl>
          <p className="hm-sales-note">
            Fotosho’s fee is 20% of each sale, on what the runner paid after any coupon; a refund returns its fee. The
            amounts here are sales before the fee.
          </p>
        </div>
        <figure className="hm-sales-chart" aria-labelledby={`chart-${cur}`}>
          <figcaption id={`chart-${cur}`}>
            {periodTitle(size)}, in {cur}
            <span>What runners paid, before refunds.</span>
          </figcaption>
          {bars.length === 0 ? (
            <p className="hm-sales-note">No paid orders in this range.</p>
          ) : (
            <>
              <ol className={many ? "hm-sales-bars hm-sales-bars--many" : "hm-sales-bars"}>
                {bars.map((bar) => (
                  <li key={bar.start}>
                    <span className={many ? "visually-hidden" : "hm-sales-bars__v"}>{money(bar.salesMinor, cur)}</span>
                    <span className="hm-sales-bars__col" aria-hidden="true">
                      <span style={{ "--v": bar.height } as CSSProperties} />
                    </span>
                    <span className={many ? "visually-hidden" : "hm-sales-bars__l"}>{bar.label}</span>
                    <span className={many ? "visually-hidden" : "hm-sales-bars__o"}>{ordersWord(bar.orders)}</span>
                  </li>
                ))}
              </ol>
              {many && first && last ? (
                <p className="hm-sales-bars__axis" aria-hidden="true">
                  <span>{first.label}</span>
                  <span>{last.label}</span>
                </p>
              ) : null}
              {many && highest ? (
                <p className="hm-sales-note">
                  Highest: {highest.label}, {money(highest.salesMinor, cur)} from {ordersWord(highest.orders)}.
                </p>
              ) : null}
            </>
          )}
        </figure>
      </div>

      <dl className="hm-sales-figs">
        <div>
          <dt>Paid orders</dt>
          <dd>{count(summary.paidOrders)}</dd>
        </div>
        <div>
          <dt>Average order</dt>
          <dd>{money(summary.averageOrderMinor, cur)}</dd>
        </div>
        <div>
          <dt>Coupon discounts</dt>
          <dd>{money(summary.discountMinor, cur)}</dd>
        </div>
      </dl>

      <div className="hm-sales-two">
        <section className="hm-sales-part" aria-labelledby={`sold-${cur}`}>
          <h4 id={`sold-${cur}`}>What sold</h4>
          {whole === 0n ? (
            <p className="hm-sales-note">Nothing sold in this range.</p>
          ) : (
            <>
              <div className="hm-sales-split" role="img" aria-label={`Single photos ${photoShare}%, all-photo packages ${packShare}%`}>
                {photo > 0n ? <span className="hm-sales-split__a" style={{ width: `${photoShare}%` }} /> : null}
                {pack > 0n ? <span className="hm-sales-split__b" style={{ width: `${packShare}%` }} /> : null}
              </div>
              <dl className="hm-sales-terms">
                <div>
                  <dt><span className="hm-sales-sw hm-sales-sw--a" aria-hidden="true" />Single photos, {count(summary.photosSold)} sold</dt>
                  <dd>{money(photo, cur)}, {photoShare}%</dd>
                </div>
                <div>
                  <dt><span className="hm-sales-sw hm-sales-sw--b" aria-hidden="true" />All-photo packages, {count(summary.packagesSold)} sold</dt>
                  <dd>{money(pack, cur)}, {packShare}%</dd>
                </div>
              </dl>
              <p className="hm-sales-note">At list price, before coupon discounts.</p>
            </>
          )}
        </section>
        <section className="hm-sales-part" aria-labelledby={`coupons-${cur}`}>
          <h4 id={`coupons-${cur}`}>Coupons used</h4>
          {used.length === 0 ? (
            <p className="hm-sales-note">No paid orders used a coupon in this range.</p>
          ) : (
            <div className="hm-sales-twrap">
              <table className="hm-sales-tbl">
                <thead>
                  <tr>
                    <th scope="col">Coupon</th>
                    <th scope="col" className="hm-sales-num">Orders</th>
                    <th scope="col" className="hm-sales-num">Discount given</th>
                    <th scope="col" className="hm-sales-num">Sales</th>
                  </tr>
                </thead>
                <tbody>
                  {used.map((coupon) => (
                    <tr key={coupon.couponId}>
                      <td className="hm-sales-wrap">
                        {coupon.name} <span className="hm-sales-muted">{coupon.percentOff}% off</span>
                      </td>
                      <td className="hm-sales-num">{count(coupon.paidOrders)}</td>
                      <td className="hm-sales-num">{money(coupon.discountMinor, cur)}</td>
                      <td className="hm-sales-num">{money(coupon.salesMinor, cur)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}
