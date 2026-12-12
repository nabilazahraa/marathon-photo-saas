"use client";

import { useEffect, useRef, useState } from "react";
import { shouldLeaveNow } from "../../../../../lib/payment-return.ts";

export interface LeavingViewProps {
  orderId: string;
  /** The gateway's payment page (PayFast's PostTransaction). */
  action: string;
  /** Every field the gateway expects, exactly as the API supplied them. */
  fields: Array<[string, string]>;
  /** What is being bought, for example "2 photos". */
  label: string;
  /** The total, formatted. */
  total: string;
  galleryHref: string | null;
}

/**
 * P5-012: hands the runner over to the payment gateway. PayFast's payment page is opened by
 * a form post from the browser, so this page carries that form and posts it by itself, once
 * per tab per order; after that (the browser's Back button, or no script) the button does
 * it. Nothing is paid or decided here.
 */
export function LeavingView({ orderId, action, fields, label, total, galleryHref }: LeavingViewProps) {
  const form = useRef<HTMLFormElement>(null);
  // After the first hand-off in this tab the page waits for the button.
  const [waiting, setWaiting] = useState(false);
  useEffect(() => {
    let storage: Storage | null = null;
    try {
      storage = window.sessionStorage;
    } catch {
      // Storage is blocked: hand over anyway.
    }
    if (shouldLeaveNow(storage, orderId)) form.current?.submit();
    else setWaiting(true);
  }, [orderId]);
  return (
    <section className="card" aria-labelledby="leaving-title">
      <h2 id="leaving-title" style={{ marginTop: 0 }}>{waiting ? "Continue to the payment page" : "Taking you to the payment page"}</h2>
      <p>
        You are paying <strong>{total}</strong> for {label.toLowerCase()}. Payment happens on the payment
        provider&apos;s page; you come back here afterwards and your photos unlock once the payment is confirmed.
      </p>
      <form ref={form} method="post" action={action}>
        {fields.map(([name, value]) => (
          <input key={name} type="hidden" name={name} value={value} />
        ))}
        <div className="actions">
          <button type="submit">Continue to payment</button>
          {galleryHref ? (
            <a className="button button-outline" href={galleryHref}>← Back to your photos</a>
          ) : (
            <a className="button button-outline" href="/participant/orders">Your orders</a>
          )}
        </div>
      </form>
      <p className="section-note" style={{ marginTop: 16, marginBottom: 0 }}>
        Changed your mind? Cancel on the payment page. A payment you leave unfinished ends by itself.
      </p>
    </section>
  );
}
