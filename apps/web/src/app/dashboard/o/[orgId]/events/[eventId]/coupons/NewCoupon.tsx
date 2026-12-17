"use client";

import { useState, useSyncExternalStore, type ReactNode } from "react";
import {
  APPLIES_CHOICES,
  PERCENTS,
  preview,
  previewMissing,
  previewNote,
  type CouponAppliesTo,
  type PreviewPrice,
} from "../../../../../../../lib/coupons.ts";

const noop = () => () => {};

/**
 * P6-031 (round 27): the New coupon form beside the money preview. The form posts the same
 * fields to the same server action as before (P5-013); the preview only shows what a runner
 * pays at this event's prices, with the API's rounding. Fotosho's 20% and what the organizer
 * gets are not worked out: the fee code has not changed and its rounding is undecided.
 */
export function NewCoupon({
  organizationId,
  eventId,
  timezoneName,
  prices,
  action,
  children,
}: {
  organizationId: string;
  eventId: string;
  timezoneName: string;
  /** The event's prices, or null when they could not be read. */
  prices: PreviewPrice[] | null;
  action: (form: FormData) => Promise<void>;
  /** How coupons work, under the preview. */
  children: ReactNode;
}) {
  const [percent, setPercent] = useState(20);
  const [appliesTo, setAppliesTo] = useState<CouponAppliesTo>("any");
  const [kind, setKind] = useState<"shared" | "single_use">("shared");
  // Before the page is interactive every field stays usable; after, the other kind's fields
  // are switched off so a value left in a hidden field never blocks the form.
  const live = useSyncExternalStore(noop, () => true, () => false);
  const items = preview(prices ?? [], percent, appliesTo);
  const missing = previewMissing(prices, appliesTo);
  return (
    <div className="hm-cp-rv">
      <form className="hm-cp-form" action={action}>
        <input type="hidden" name="organizationId" value={organizationId} />
        <input type="hidden" name="eventId" value={eventId} />
        <label className="hm-cp-field">
          <span>Name <span className="hm-cp-muted">for you, not the code</span></span>
          <input name="name" required maxLength={80} placeholder="Finisher discount" />
        </label>
        <div className="hm-cp-frow">
          <label className="hm-cp-field hm-cp-field--pick">
            <span>Discount</span>
            <select name="percentOff" value={String(percent)} onChange={(e) => setPercent(Number(e.currentTarget.value))}>
              {PERCENTS.map((p) => (
                <option key={p} value={p}>{p}% off</option>
              ))}
            </select>
          </label>
          <label className="hm-cp-field hm-cp-field--grow">
            <span>Applies to</span>
            <select name="appliesTo" value={appliesTo} onChange={(e) => setAppliesTo(e.currentTarget.value as CouponAppliesTo)}>
              {APPLIES_CHOICES.map((choice) => (
                <option key={choice.value} value={choice.value}>{choice.label}</option>
              ))}
            </select>
          </label>
        </div>
        <fieldset className="hm-cp-kinds">
          <legend>Codes</legend>
          <label className="hm-cp-kind">
            <input type="radio" name="kind" value="shared" checked={kind === "shared"} onChange={() => setKind("shared")} />
            <span><strong>One shared code</strong><span className="hm-cp-muted">for everyone, like a poster or a newsletter</span></span>
          </label>
          <fieldset className="hm-cp-kbody" disabled={live && kind !== "shared"}>
            <legend className="visually-hidden">One shared code</legend>
            <label className="hm-cp-field">
              <span>Code <span className="hm-cp-muted">6 or more letters and digits, or leave empty and we make one</span></span>
              <input name="code" maxLength={40} pattern="[A-Za-z0-9 \-]{6,40}" placeholder="RACEDAY20" autoComplete="off" />
            </label>
            <label className="hm-cp-field hm-cp-field--n">
              <span>Use limit <span className="hm-cp-muted">optional</span></span>
              <input name="maxUses" type="number" min={1} max={100000} inputMode="numeric" />
            </label>
          </fieldset>
          <label className="hm-cp-kind">
            <input type="radio" name="kind" value="single_use" checked={kind === "single_use"} onChange={() => setKind("single_use")} />
            <span><strong>Single-use codes</strong><span className="hm-cp-muted">one per person, each works once</span></span>
          </label>
          <fieldset className="hm-cp-kbody" disabled={live && kind !== "single_use"}>
            <legend className="visually-hidden">Single-use codes</legend>
            <label className="hm-cp-field hm-cp-field--n">
              <span>How many codes <span className="hm-cp-muted">up to 1,000</span></span>
              <input name="count" type="number" min={1} max={1000} defaultValue={50} inputMode="numeric" />
            </label>
            <p className="hm-cp-hint">Each code works once. Download them as a CSV after creating the coupon, to hand out.</p>
          </fieldset>
        </fieldset>
        <label className="hm-cp-field hm-cp-field--n">
          <span>Expires <span className="hm-cp-muted">optional, {timezoneName} time</span></span>
          <input name="expiresAt" type="datetime-local" />
        </label>
        <div className="hm-cp-save">
          <button type="submit" className="hm-btn hm-btn--primary">Create coupon</button>
          <span>Each runner can use a coupon once.</span>
        </div>
      </form>
      <div className="hm-cp-side">
        <section className="hm-cp-prev" aria-labelledby="cp-prev-title" aria-live="polite">
          <h3 id="cp-prev-title">With {percent}% off</h3>
          <p className="hm-cp-note">At this event’s prices. Changes as you pick the discount and what it applies to.</p>
          {items.length > 0 ? (
            <div className="hm-cp-prev__items">
              {items.map((item) => (
                <div key={item.kind}>
                  <p className="hm-cp-prev__what">{item.what}</p>
                  <dl className="hm-cp-terms">
                    <div><dt>Runner pays</dt><dd>{item.pays}</dd></div>
                  </dl>
                </div>
              ))}
            </div>
          ) : null}
          {missing ? <p className="hm-cp-note">{missing}</p> : null}
          <p className="hm-cp-note">{previewNote(percent)}</p>
          <p className="hm-cp-note">Fotosho’s 20% is of what the runner pays after the discount.</p>
        </section>
        {children}
      </div>
    </div>
  );
}
