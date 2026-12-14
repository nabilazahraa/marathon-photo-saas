"use client";

import { useState } from "react";
import { currencyChoices } from "../../../../../../../lib/money.ts";

export interface PriceRow {
  /** Form field prefix, as the action reads it. */
  field: "singlePhoto" | "allEventPhotos";
  label: string;
  detail: string;
  /** The current price as typed ("500"), or null when the product is not offered. */
  amount: string | null;
}

/**
 * The event's price list: one currency, and per product a tick to sell it and its price in
 * the currency's main unit. The server action converts amounts to minor units.
 */
export function PricingForm({
  organizationId,
  eventId,
  currency,
  lockedCurrency,
  mixedCurrencies,
  rows,
  action,
}: {
  organizationId: string;
  eventId: string;
  currency: string;
  /** The event's payment account currency: checkout refuses prices in any other. */
  lockedCurrency: string | null;
  /** Set when the saved prices use different currencies (from before one currency per event). */
  mixedCurrencies: string[] | null;
  rows: PriceRow[];
  action: (form: FormData) => Promise<void>;
}) {
  const [code, setCode] = useState(lockedCurrency ?? currency);
  const [offered, setOffered] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(rows.map((row) => [row.field, row.amount !== null])),
  );
  return (
    <form action={action} className="pricing-form">
      <input type="hidden" name="organizationId" value={organizationId} />
      <input type="hidden" name="eventId" value={eventId} />
      <div className="pricing-head">
        <div>
          <h2 className="card-title">Photo prices</h2>
          <p className="muted">What runners pay. You keep all photo sales.</p>
        </div>
        {lockedCurrency ? (
          <p className="pricing-currency">
            <input type="hidden" name="currency" value={lockedCurrency} />
            Currency <strong>{lockedCurrency}</strong>
            <span className="muted">set by this event&rsquo;s payments</span>
          </p>
        ) : (
          <label className="pricing-currency">
            Currency
            <select name="currency" value={code} onChange={(event) => setCode(event.currentTarget.value)}>
              {currencyChoices(currency).map((choice) => (
                <option key={choice} value={choice}>{choice}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {mixedCurrencies ? (
        <p className="notice-warn" role="note">
          Your products currently use different currencies ({mixedCurrencies.join(" and ")}). Saving puts both in{" "}
          {code}: check each amount first.
        </p>
      ) : null}

      <ul className="price-rows">
        {rows.map((row) => {
          const on = offered[row.field] ?? false;
          return (
            <li key={row.field} className={on ? "price-row" : "price-row price-row-off"}>
              <label className="price-offer">
                <input
                  type="checkbox"
                  name={`${row.field}Offered`}
                  checked={on}
                  onChange={(event) => {
                    const checked = event.currentTarget.checked;
                    setOffered((now) => ({ ...now, [row.field]: checked }));
                  }}
                />
                <span>
                  <strong>{row.label}</strong>
                  <span className="muted">{on ? row.detail : "Not for sale"}</span>
                </span>
              </label>
              <label className="price-amount">
                <span className="visually-hidden">{row.label} price in {code}</span>
                <span className="price-currency" aria-hidden="true">{code}</span>
                <input
                  name={`${row.field}Amount`}
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="0"
                  defaultValue={row.amount ?? ""}
                  disabled={!on}
                  required={on}
                  pattern="\s*(\d{1,3}([, ]\d{3})+(\.\d{1,2})?|\d+(\.\d{1,2})?)\s*"
                  title="An amount like 500 or 1250.50"
                />
              </label>
            </li>
          );
        })}
      </ul>

      <div className="pricing-save">
        <button type="submit">Save prices</button>
        <span className="muted">Untick a product to stop selling it.</span>
      </div>
    </form>
  );
}
