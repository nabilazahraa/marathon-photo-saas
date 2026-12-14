import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatMinor, statusLabel, statusTone } from "../../../../../../../components/format.ts";
import { amountInput, DEFAULT_CURRENCY } from "../../../../../../../lib/money.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import type { Page, Price, Usage } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { updatePricing } from "../actions.ts";
import { PricingForm, type PriceRow } from "./PricingForm.tsx";

const KINDS = [
  { kind: "single_photo", field: "singlePhoto", label: "Single photo", detail: "Runners buy their photos one at a time." },
  {
    kind: "all_event_photos",
    field: "allEventPhotos",
    label: "All event photos",
    detail: "One price for every photo of the runner at this event.",
  },
] as const;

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
  const [prices, usage, payments] = await Promise.all([
    load(client.get<Page<Price>>(`${api}/pricing`)),
    load(client.get<Usage>(`${api}/usage`)),
    // Only to fix the currency to the payment account's; the page works without it.
    client.get<EventPayments>(`${api}/payments`).catch(() => null),
  ]);
  const used = [...new Set(prices.items.map((p) => p.currency))];
  // Locked only while selling is on: checkout then refuses prices in any other currency. With
  // selling off the organizer may change it (the Sales page then turns selling on in it).
  const lockedCurrency =
    payments?.enabled && payments.currency && /^[A-Z]{3}$/.test(payments.currency) ? payments.currency : null;
  const current = new Map(prices.items.map((p) => [p.productKind, p]));
  const rows: PriceRow[] = KINDS.map(({ kind, field, label, detail }) => {
    const price = current.get(kind);
    return { field, label, detail, amount: price ? amountInput(price.priceMinor) : null };
  });
  const contract = usage.feeContract;
  return (
    <>
      <Flash params={await searchParams} />
      <section className="card">
        <PricingForm
          organizationId={org.id}
          eventId={event.id}
          currency={used[0] ?? DEFAULT_CURRENCY}
          lockedCurrency={lockedCurrency}
          savedCurrencies={used}
          rows={rows}
          action={updatePricing}
        />
      </section>

      <section className="card" aria-labelledby="usage-title">
        <div className="pricing-head">
          <div>
            <h2 id="usage-title" className="card-title">Usage</h2>
            <p className="muted">
              {contract
                ? "Your plan with the platform and how much of it this event has used."
                : "No plan yet: the platform team sets it up."}
            </p>
          </div>
          {contract ? <span className={`badge ${statusTone(contract.status)}`}>{statusLabel(contract.status)}</span> : null}
        </div>
        <ul className="stats">
          <li><strong>{usage.acceptedPhotoCount.toLocaleString("en-GB")}</strong> Photos uploaded</li>
          <li><strong>{usage.registeredParticipantCount.toLocaleString("en-GB")}</strong> Runners registered</li>
          {contract ? (
            <>
              <li>
                <strong>{usage.includedPhotosRemaining?.toLocaleString("en-GB") ?? "—"}</strong>
                Included photos left, of {contract.includedUniquePhotoCount.toLocaleString("en-GB")}
              </li>
              <li className={Number(usage.overagePhotoCount ?? 0) > 0 ? "alert" : undefined}>
                <strong>{usage.overagePhotoCount?.toLocaleString("en-GB") ?? "—"}</strong> Photos over the plan
              </li>
            </>
          ) : null}
        </ul>
        {contract ? (
          <dl className="plan-terms">
            <div><dt>Plan fee</dt><dd>{formatMinor(contract.fixedFeeMinor, contract.currency)}</dd></div>
            <div><dt>Each extra photo</dt><dd>{formatMinor(contract.perExtraPhotoMinor, contract.currency)}</dd></div>
            <div><dt>Runner limit</dt><dd>{contract.participantTierLimit.toLocaleString("en-GB")}</dd></div>
            <div><dt>Estimated extra charge</dt><dd>{formatMinor(usage.estimatedOverageMinor, contract.currency)}</dd></div>
          </dl>
        ) : null}
      </section>
    </>
  );
}
