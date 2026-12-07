import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatMinor } from "../../../../../../../components/format.ts";
import type { Page, Price, Usage } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { updatePricing } from "../actions.ts";

const KINDS = [
  { kind: "single_photo", field: "singlePhoto", label: "Single photo" },
  { kind: "all_event_photos", field: "allEventPhotos", label: "All event photos" },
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
  const [prices, usage] = await Promise.all([
    load(client.get<Page<Price>>(`${api}/pricing`)),
    load(client.get<Usage>(`${api}/usage`)),
  ]);
  const current = new Map(prices.items.map((p) => [p.productKind, p]));
  const contract = usage.feeContract;
  return (
    <>
      <Flash params={await searchParams} />
      <h2 style={{ marginTop: 0 }}>Photo prices</h2>
      <p className="section-note">
        Organizers keep all photo sales. Leave an amount empty to stop offering that product.
      </p>
      <form className="stack" action={updatePricing}>
        <input type="hidden" name="organizationId" value={org.id} />
        <input type="hidden" name="eventId" value={event.id} />
        {KINDS.map(({ kind, field, label }) => {
          const price = current.get(kind);
          return (
            <fieldset key={kind}>
              <legend>{label}{price ? ` — now ${formatMinor(price.priceMinor, price.currency)}` : " — not offered"}</legend>
              <label>
                Amount in minor units
                <input name={`${field}Minor`} type="number" min={0} inputMode="numeric" defaultValue={price?.priceMinor ?? ""} />
                <span className="hint">The smallest currency unit: enter 50000 for PKR 500.00.</span>
              </label>
              <label>
                Currency code
                <input name={`${field}Currency`} maxLength={3} pattern="[A-Za-z]{3}" placeholder="PKR" defaultValue={price?.currency ?? ""} />
              </label>
            </fieldset>
          );
        })}
        <button type="submit">Save prices</button>
      </form>

      <h2>Usage</h2>
      <div className="table-wrap">
        <table>
          <tbody>
            <tr><th>Accepted unique photos</th><td>{usage.acceptedPhotoCount}</td></tr>
            <tr><th>Active registrations</th><td>{usage.registeredParticipantCount}</td></tr>
            {contract ? (
              <>
                <tr><th>Fee contract</th><td>{contract.status}</td></tr>
                <tr><th>Participant tier limit</th><td>{contract.participantTierLimit}</td></tr>
                <tr><th>Fixed fee</th><td>{formatMinor(contract.fixedFeeMinor, contract.currency)}</td></tr>
                <tr><th>Included photos</th><td>{contract.includedUniquePhotoCount}</td></tr>
                <tr><th>Included photos remaining</th><td>{usage.includedPhotosRemaining ?? "—"}</td></tr>
                <tr><th>Overage photos</th><td>{usage.overagePhotoCount ?? "—"}</td></tr>
                <tr><th>Estimated overage</th><td>{formatMinor(usage.estimatedOverageMinor, contract.currency)}</td></tr>
              </>
            ) : (
              <tr><th>Fee contract</th><td>None yet. The platform team sets this up.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}
