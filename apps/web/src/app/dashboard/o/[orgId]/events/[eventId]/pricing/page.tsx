import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import { amountInput, DEFAULT_CURRENCY } from "../../../../../../../lib/money.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import {
  FEE_PERCENT,
  feeCell,
  priceAmount,
  priceCell,
  runnerLines,
  salesLedger,
  sellingLine,
  type Selling,
} from "../../../../../../../lib/pricing.ts";
import { eventNavGroups } from "../../../../../../../lib/roles.ts";
import type { SalesSummary } from "../../../../../../../lib/sales.ts";
import type { Page, Price } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { updatePricing } from "../actions.ts";
import { PricingForm, type PriceRow } from "./PricingForm.tsx";
import "./pricing.css";

const KINDS = [
  { kind: "single_photo", field: "singlePhoto", label: "Single photo", detail: "Runners buy their photos one at a time." },
  {
    kind: "all_event_photos",
    field: "allEventPhotos",
    label: "All event photos",
    detail: "One price for every photo of the runner at this event, including any added later.",
  },
] as const;

/**
 * The sales figures are an extra: when they are busy or refused the section says so and the
 * prices still save. An expired session still goes to sign-in.
 */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

/**
 * P6-028: Prices and fees, built from the round 24 boards. Owners, admins and assigned billing
 * members (the "billing" gate). Fotosho's 20% fee (owner decision, 17 December 2026) is shown
 * as words with the real sales the API reports; no fee, take-home or "yours" amount is worked
 * out, because the API still runs the old fee contracts and the fee's rounding, and whether
 * Free and Prepaid galleries carry one, are open. The fee contract (plan, included photos,
 * photo counting) is no longer shown here.
 */
export default async function PricingPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const api = `/v1/organizer/events/${event.id}`;
  const [prices, payments, sales] = await Promise.all([
    load(client.get<Page<Price>>(`${api}/pricing`)),
    // Whether selling is on, and to say when saving moves it to a new currency; the page works without it.
    client.get<EventPayments>(`${api}/payments`).catch(() => null),
    optional(client.get<SalesSummary>(`${api}/sales/summary`)),
  ]);
  const used = [...new Set(prices.items.map((p) => p.currency))];
  const sellingCurrency =
    payments?.enabled && payments.currency && /^[A-Z]{3}$/.test(payments.currency) ? payments.currency : null;
  const current = new Map(prices.items.map((p) => [p.productKind, p]));
  const rows: PriceRow[] = KINDS.map(({ kind, field, label, detail }) => {
    const price = current.get(kind);
    return { field, label, detail, amount: price ? amountInput(price.priceMinor) : null };
  });

  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  // A link is shown only when this role has that page in its sidebar.
  const pages = new Set(eventNavGroups(org.role, base).flatMap((group) => group.items.map((item) => item.href)));
  const href = (path: string) => (pages.has(`${base}/${path}`) ? `${base}/${path}` : null);

  const mode = event.galleryMode;
  const single = priceAmount(current.get("single_photo"));
  const pkg = priceAmount(current.get("all_event_photos"));
  const selling: Selling = payments === null ? null : sellingCurrency ? { on: true, currency: sellingCurrency } : { on: false };
  const cells = [priceCell(mode, single, pkg), feeCell(mode)];
  const sell = sellingLine(mode, selling, single !== null || pkg !== null);
  const sellHref = href(sell.link);
  const totals = sales?.currencies ?? [];
  const salesHref = href("sales");

  return (
    <div className="hm hm-pr">
      <p className="hm-pr-lede">
        What runners pay for their photos, and what you keep. Fotosho takes {FEE_PERCENT}% of each sale.
      </p>
      <Flash params={await searchParams} />

      <section className="hm-pr-stand" aria-labelledby="stand-title">
        <h2 id="stand-title" className="visually-hidden">Where selling stands</h2>
        <ul className="hm-pr-stand__row">
          {cells.map((cell, index) => (
            <li key={cell.what} className={index === 0 ? "hm-pr-stand__c is-key" : "hm-pr-stand__c"}>
              <span className="hm-pr-stand__n">{cell.n}</span>
              <span className="hm-pr-stand__what">{cell.what}</span>
              <span className="hm-pr-stand__then">{cell.then}</span>
            </li>
          ))}
          <li className="hm-pr-stand__proc">
            <p>
              {sell.lead ? <strong>{sell.lead}</strong> : null}
              {sell.lead ? " " : null}
              {sell.rest}
            </p>
            {sellHref ? (
              <p>
                <Link className="hm-link" href={sellHref}>{sell.link === "sales" ? "Sales and refunds" : "Gallery mode"}</Link>
              </p>
            ) : null}
          </li>
        </ul>
      </section>

      <div className="hm-pr-cols">
        <div className="hm-pr-main">
          <section className="hm-pr-sec" aria-labelledby="prices-title">
            <PricingForm
              organizationId={org.id}
              eventId={event.id}
              currency={used[0] ?? sellingCurrency ?? DEFAULT_CURRENCY}
              sellingCurrency={sellingCurrency}
              savedCurrencies={used}
              rows={rows}
              action={updatePricing}
            />
          </section>

          <section className="hm-pr-sec" aria-labelledby="fee-title">
            <div className="hm-pr-sec__head">
              <div>
                <h2 id="fee-title">Fotosho’s fee</h2>
                <p className="hm-pr-note">Taken from each sale. No other charges for this event.</p>
              </div>
            </div>
            <div className="hm-pr-fee">
              <div className="hm-pr-fee__rate">
                <span className="hm-pr-fee__n">{FEE_PERCENT}%</span>
                <span className="hm-pr-fee__what">of what each runner pays</span>
                <span className="hm-pr-fee__then">The other {100 - FEE_PERCENT}% is yours.</span>
              </div>
              <div className="hm-pr-fee__side">
                {sales === null ? (
                  <p className="hm-pr-note">
                    This event’s sales didn’t load. Prices still save
                    {salesHref ? <>; see <Link className="hm-link" href={salesHref}>Sales and refunds</Link>.</> : "."}
                  </p>
                ) : totals.length === 0 ? (
                  <p className="hm-pr-note">No sales yet. Once runners buy, this shows what they paid and what was refunded.</p>
                ) : (
                  totals.map((total) => (
                    <div key={total.currency} className="hm-pr-books">
                      <h3>So far, in {total.currency}</h3>
                      <dl className="hm-pr-terms">
                        {salesLedger(total).map((row) => (
                          <div key={row.label}>
                            <dt>{row.label}</dt>
                            <dd>{row.value}</dd>
                          </div>
                        ))}
                      </dl>
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>
        </div>

        <div className="hm-pr-side">
          {mode === "paid" ? (
            <section className="hm-pr-panel" aria-labelledby="runners-title">
              <h2 id="runners-title">What runners see</h2>
              <div className="hm-pr-shop">
                {runnerLines(single, pkg).map((line) => (
                  <p key={line.text} className={line.when ? "hm-pr-shop__line hm-pr-shop__line--when" : "hm-pr-shop__line"}>
                    {line.when ? <span className="hm-pr-shop__when">{line.when}</span> : null}
                    {line.text}
                  </p>
                ))}
              </div>
              <p className="hm-pr-note">
                In each runner’s gallery, above their photos, once selling is on. Runners can enter a code from your
                Coupons page for a percentage off.
              </p>
            </section>
          ) : null}
          <section className="hm-pr-panel" aria-labelledby="how-title">
            <h2 id="how-title">How the fee works</h2>
            <dl className="hm-pr-key">
              <div><dt>{FEE_PERCENT}% of what the runner pays</dt><dd>After any coupon: the fee is on the price the runner paid.</dd></div>
              <div><dt>Refunds</dt><dd>When a sale is refunded, its fee is returned with it.</dd></div>
              <div><dt>Free and prepaid galleries</dt><dd>Nothing is sold. How these galleries are charged is still to be decided.</dd></div>
              <div><dt>Nothing else</dt><dd>No charge for uploads, photos or runners.</dd></div>
            </dl>
          </section>
        </div>
      </div>
    </div>
  );
}
