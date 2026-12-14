/**
 * Prices are typed as ordinary amounts ("500", "1,250.50") and stored by the API in minor
 * units (paisa, cents). Every currency offered here has two decimal places, as formatMinor
 * assumes, so 1 unit = 100 minor units.
 */
export const PRICE_CURRENCIES = ["PKR", "USD", "EUR", "GBP", "AED", "SAR"] as const;
export const DEFAULT_CURRENCY = "PKR";
/** Largest price accepted: 10 million in the currency's main unit. */
export const MAX_PRICE_MINOR = 1_000_000_000;

/**
 * Parses a typed amount to minor units: digits with optional thousands commas or spaces and
 * up to two decimals. Returns null for an empty field, "too_large" over the limit and
 * "invalid" for anything else.
 */
export function parseAmount(raw: string): number | null | "invalid" | "too_large" {
  const text = raw.trim();
  if (!text) return null;
  const match = /^(\d{1,3}(?:[, ]\d{3})+|\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match) return "invalid";
  const whole = Number((match[1] ?? "").replace(/[, ]/g, ""));
  const fraction = Number((match[2] ?? "").padEnd(2, "0"));
  const minor = whole * 100 + fraction;
  return Number.isSafeInteger(minor) && minor <= MAX_PRICE_MINOR ? minor : "too_large";
}

/** Minor units as the amount to show in a price field: "50000" → "500", "125050" → "1250.50". */
export function amountInput(minor: string | number): string {
  const value = BigInt(minor);
  const whole = value / 100n;
  const cents = value % 100n;
  return cents === 0n ? whole.toString() : `${whole}.${cents.toString().padStart(2, "0")}`;
}

/** The currencies to offer: the usual list, plus the one already in use if it is another. */
export function currencyChoices(current: string | null | undefined): string[] {
  const list: string[] = [...PRICE_CURRENCIES];
  if (current && /^[A-Z]{3}$/.test(current) && !list.includes(current)) list.push(current);
  return list;
}
