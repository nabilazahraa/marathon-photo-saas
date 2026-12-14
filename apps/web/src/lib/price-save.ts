import { ApiError } from "./api-client.ts";
import { FormError } from "./forms.ts";
import type { EventPayments } from "./payouts.ts";

export interface PriceBody {
  singlePhoto: { priceMinor: number; currency: string } | null;
  allEventPhotos: { priceMinor: number; currency: string } | null;
}

/** The two staff API calls this needs; the staff client in actions, a fake in tests. */
export interface PriceApi {
  get<T>(path: string): Promise<T>;
  send<T>(method: "PUT", path: string, opts: { body: unknown }): Promise<T>;
}

/**
 * Saves the event's prices. Checkout sells only in the payment currency, and the API refuses
 * to turn selling on while a price is in another one. So when selling is on and the new prices
 * use another currency, this turns selling off, saves the prices and turns selling back on in
 * the new currency: one step for the organizer. Runners cannot start a purchase in between.
 *
 * Returns "saved", or "currency_changed" when selling moved to the new currency. Throws a
 * FormError naming what state it left when a step after the first fails.
 */
export async function savePrices(
  client: PriceApi,
  api: string,
  body: PriceBody,
  code: string,
): Promise<"saved" | "currency_changed"> {
  const offered = body.singlePhoto !== null || body.allEventPhotos !== null;
  const payments = offered ? await client.get<EventPayments>(`${api}/payments`) : null;
  const from = payments?.enabled ? payments.currency : null;
  if (!from || from === code) {
    await client.send("PUT", `${api}/pricing`, { body });
    return "saved";
  }

  // Selling could not be turned back on, so do not start: nothing changes.
  if (!payments?.providerReady) throw new FormError("payments not set up", "currency_switch_unavailable");

  await client.send("PUT", `${api}/payments`, { body: { enabled: false } });
  try {
    await client.send("PUT", `${api}/pricing`, { body });
  } catch (error) {
    // Nothing else changed: put selling back as it was before reporting the failure.
    try {
      await client.send("PUT", `${api}/payments`, { body: { enabled: true, currency: from } });
    } catch (restore) {
      expired(restore);
      throw new FormError("prices not saved; selling left off", "prices_unsaved_selling_off");
    }
    throw error;
  }
  try {
    await client.send("PUT", `${api}/payments`, { body: { enabled: true, currency: code } });
  } catch (error) {
    expired(error);
    throw new FormError("prices saved; selling left off", "prices_saved_selling_off");
  }
  return "currency_changed";
}

/** An expired sign-in keeps its own handling (the sign-in page), not a save message. */
function expired(error: unknown) {
  if (error instanceof ApiError && error.status === 401) throw error;
}
