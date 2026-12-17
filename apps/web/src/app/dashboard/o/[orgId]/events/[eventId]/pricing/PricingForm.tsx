"use client";

import { useState } from "react";
import { currencyChoices, parseAmount } from "../../../../../../../lib/money.ts";
import { packageLine } from "../../../../../../../lib/pricing.ts";

export interface PriceRow {
  /** Form field prefix, as the action reads it. */
  field: "singlePhoto" | "allEventPhotos";
  label: string;
  detail: string;
  /** The current price as typed ("500"), or null when the product is not offered. */
  amount: string | null;
}

function NoteIcon() {
  return (
    <svg className="hm-pr-ico" viewBox="0 0 20 20" aria-hidden="true">
      <circle cx="10" cy="10" r="7" />
      <path d="M10 9v5M10 6.5v.01" />
    </svg>
  );
}

/** A typed amount in minor units, or null while it is empty or not an amount. */
function typed(text: string | undefined): bigint | null {
  const minor = parseAmount(text ?? "");
  return typeof minor === "number" ? BigInt(minor) : null;
}

/**
 * The event's price list (round 24, Photo prices): one currency, and per product a tick to
 * sell it and its price in the currency's main unit. The server action converts amounts to
 * minor units. Under the package row, a line says when runners are offered it, worked out
 * from the amounts as typed (the same rule the runner's gallery uses).
 */
export function PricingForm({
  organizationId,
  eventId,
  currency,
  sellingCurrency,
  savedCurrencies,
  rows,
  action,
}: {
  organizationId: string;
  eventId: string;
  currency: string;
  /** The currency selling is on in, or null while selling is off. */
  sellingCurrency: string | null;
  /** Currencies of the saved prices; older price lists may use more than one. */
  savedCurrencies: string[];
  rows: PriceRow[];
  action: (form: FormData) => Promise<void>;
}) {
  const [code, setCode] = useState(currency);
  const [offered, setOffered] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(rows.map((row) => [row.field, row.amount !== null])),
  );
  const [amounts, setAmounts] = useState<Record<string, string>>(() =>
    Object.fromEntries(rows.map((row) => [row.field, row.amount ?? ""])),
  );
  // With nothing for sale the currency does not matter, so neither note applies.
  const selling = rows.some((row) => offered[row.field]);
  const price = (field: PriceRow["field"]) => {
    const minor = offered[field] ? typed(amounts[field]) : null;
    return minor === null ? null : { minor, currency: code };
  };
  const then = packageLine(price("singlePhoto"), price("allEventPhotos"));
  return (
    <form action={action} className="hm-pr-form">
      <input type="hidden" name="organizationId" value={organizationId} />
      <input type="hidden" name="eventId" value={eventId} />
      <div className="hm-pr-sec__head">
        <div>
          <h2 id="prices-title">Photo prices</h2>
          <p className="hm-pr-note">What runners pay, in one currency. Amounts like 500 or 1,250.50.</p>
        </div>
        <label className="hm-pr-cur">
          <span>Currency</span>
          <select name="currency" value={code} onChange={(event) => setCode(event.currentTarget.value)}>
            {currencyChoices(currency).map((choice) => (
              <option key={choice} value={choice}>{choice}</option>
            ))}
          </select>
        </label>
      </div>
      {selling && savedCurrencies.some((saved) => saved !== code) ? (
        <p className="hm-pr-warn" role="note">
          <NoteIcon />
          <span>
            Your saved prices are in {savedCurrencies.join(" and ")}. Saving puts every price in {code}: check each
            amount first.
          </span>
        </p>
      ) : null}
      {selling && sellingCurrency && sellingCurrency !== code ? (
        <p className="hm-pr-warn" role="note">
          <NoteIcon />
          <span>
            Runners now pay in {sellingCurrency}. Saving switches selling to {code}: it pauses for a moment, then
            turns back on.
          </span>
        </p>
      ) : null}

      <ul className="hm-pr-rows">
        {rows.map((row) => {
          const on = offered[row.field] ?? false;
          const line = row.field === "allEventPhotos" && on ? then : "";
          return (
            <li key={row.field} className={on ? "hm-pr-row" : "hm-pr-row is-off"}>
              <label className="hm-pr-tick">
                <input
                  type="checkbox"
                  name={`${row.field}Offered`}
                  checked={on}
                  onChange={(event) => {
                    const checked = event.currentTarget.checked;
                    setOffered((now) => ({ ...now, [row.field]: checked }));
                  }}
                />
                <span className="hm-pr-what">
                  <strong>{row.label}</strong>
                  <span>{on ? row.detail : "Not for sale"}</span>
                </span>
              </label>
              <label className="hm-pr-amt">
                <span className="visually-hidden">{row.label} price in {code}</span>
                <span className="hm-pr-amt__cur" aria-hidden="true">{code}</span>
                <input
                  name={`${row.field}Amount`}
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="0"
                  defaultValue={row.amount ?? ""}
                  onChange={(event) => {
                    const value = event.currentTarget.value;
                    setAmounts((now) => ({ ...now, [row.field]: value }));
                  }}
                  disabled={!on}
                  required={on}
                  pattern="\s*(\d{1,3}([, ]\d{3})+(\.\d{1,2})?|\d+(\.\d{1,2})?)\s*"
                  title="An amount like 500 or 1250.50"
                />
              </label>
              {line ? <p className="hm-pr-then">{line}</p> : null}
            </li>
          );
        })}
      </ul>

      <div className="hm-pr-save">
        <button type="submit" className="hm-btn hm-btn--primary">Save prices</button>
        <span>Untick a product to stop selling it.</span>
      </div>
    </form>
  );
}
