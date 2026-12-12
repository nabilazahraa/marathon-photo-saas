import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatDateTime } from "../../../../../../../components/format.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { createCoupon, setCouponActive } from "./actions.ts";

interface Coupon {
  id: string;
  name: string;
  percentOff: number;
  appliesTo: "any" | "single_photo" | "all_event_photos";
  kind: "shared" | "single_use";
  code: string | null;
  codeCount: number;
  maxUses: number | null;
  expiresAt: string | null;
  active: boolean;
  used: number;
  reserved: number;
}

const APPLIES: Record<Coupon["appliesTo"], string> = {
  any: "Single photos and all-photos package",
  single_photo: "Single photos",
  all_event_photos: "All-photos package",
};
const PERCENTS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100];

/** P5-013: organizer coupons, for owners, admins and assigned billing staff (like prices). */
export default async function CouponsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const { coupons } = await load(client.get<{ coupons: Coupon[] }>(`/v1/organizer/events/${event.id}/coupons`));
  const base = `/dashboard/o/${org.id}/events/${event.id}/coupons`;
  return (
    <>
      <Flash params={await searchParams} />
      <section className="card" aria-labelledby="new-coupon-title">
        <h2 id="new-coupon-title" style={{ marginTop: 0 }}>New coupon</h2>
        <p className="section-note">
          Runners type the code when they buy. Each runner can use a coupon once. A 100% coupon unlocks the photos
          straight away, with no payment.
        </p>
        <form className="stack" action={createCoupon}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <label>
            Name (for you, not shown as the code)
            <input name="name" required maxLength={80} placeholder="Finisher discount" />
          </label>
          <div className="field-row">
            <label className="narrow-field">
              Discount
              <select name="percentOff" defaultValue="20">
                {PERCENTS.map((percent) => (
                  <option key={percent} value={percent}>{percent}% off</option>
                ))}
              </select>
            </label>
            <label>
              Applies to
              <select name="appliesTo" defaultValue="any">
                {Object.entries(APPLIES).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </label>
          </div>
          <fieldset>
            <legend>Codes</legend>
            <label>
              <input type="radio" name="kind" value="shared" defaultChecked /> One shared code for everyone
            </label>
            <div className="field-row">
              <label>
                Code, 6 or more letters and digits (leave empty to generate one)
                <input name="code" maxLength={40} pattern="[A-Za-z0-9 \-]{6,40}" placeholder="RACEDAY20" autoComplete="off" />
              </label>
              <label className="narrow-field">
                Use limit (optional)
                <input name="maxUses" type="number" min={1} max={100000} inputMode="numeric" />
              </label>
            </div>
            <label>
              <input type="radio" name="kind" value="single_use" /> Single-use codes, each works once
            </label>
            <label className="narrow-field">
              How many codes
              <input name="count" type="number" min={1} max={1000} defaultValue={50} inputMode="numeric" />
            </label>
          </fieldset>
          <label className="narrow-field">
            Expires (optional, event time)
            <input name="expiresAt" type="datetime-local" />
          </label>
          <div>
            <button type="submit">Create coupon</button>
          </div>
        </form>
      </section>
      <section aria-labelledby="coupons-title">
        <h2 id="coupons-title">Coupons</h2>
        {coupons.length === 0 ? <p className="muted">No coupons yet.</p> : null}
        {coupons.map((coupon) => (
          <article key={coupon.id} className="card">
            <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>
              {coupon.name} · {coupon.percentOff}% off {coupon.active ? null : <span className="badge">Off</span>}
            </h3>
            <p>
              {APPLIES[coupon.appliesTo]}.{" "}
              {coupon.kind === "shared" ? (
                <>
                  Code <strong style={{ fontFamily: "monospace" }}>{coupon.code}</strong>
                  {coupon.maxUses !== null ? `, up to ${coupon.maxUses} uses` : ", no use limit"}.
                </>
              ) : (
                <>
                  {coupon.codeCount} single-use codes.{" "}
                  <a href={`${base}/${coupon.id}/codes.csv`} download>Download codes (CSV)</a>
                </>
              )}
            </p>
            <p>
              Used in {coupon.used} paid {coupon.used === 1 ? "order" : "orders"} (refunded ones included)
              {coupon.reserved > 0 ? `, held by ${coupon.reserved} unpaid ${coupon.reserved === 1 ? "order" : "orders"}` : ""}.
              {coupon.expiresAt ? ` Expires ${formatDateTime(coupon.expiresAt, event.timezoneName)}.` : ""}
            </p>
            <form action={setCouponActive}>
              <input type="hidden" name="organizationId" value={org.id} />
              <input type="hidden" name="eventId" value={event.id} />
              <input type="hidden" name="couponId" value={coupon.id} />
              <input type="hidden" name="active" value={coupon.active ? "false" : "true"} />
              <button type="submit" className={coupon.active ? "secondary" : undefined}>
                {coupon.active ? "Turn off" : "Turn on"}
              </button>
            </form>
          </article>
        ))}
        <p className="hint">Orders that used a coupon show it on the Sales page.</p>
      </section>
    </>
  );
}
