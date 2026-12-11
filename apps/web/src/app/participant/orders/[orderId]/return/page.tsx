import { redirect } from "next/navigation";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import { OrderApiError, parseUuidValue, type Order } from "../../../../../lib/orders.ts";
import { RETURN_POLL_SECONDS, returnStep, waitFrom, type ReturnStep } from "../../../../../lib/payment-return.ts";
import { signedInEventId } from "../../../../../server/participant.ts";
import { participantOrdersClient } from "../../../../../server/participant-orders.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Confirming your payment · Marathon Photo", robots: { index: false } };

type Query = Record<string, string | string[] | undefined>;

/** The order as the API reports it, or null when it is not available to this session. */
async function loadOrder(orderId: string): Promise<Order | null> {
  const orders = await participantOrdersClient();
  if (!orders) return null;
  try {
    return await orders.get(orderId);
  } catch (error) {
    if (error instanceof OrderApiError && (error.status === 401 || error.status === 404)) return null;
    throw error;
  }
}

/**
 * P5-012: where the payment gateway sends the runner back to. Nothing in the gateway's
 * address is read or trusted: the order is paid only when the API says so, after the
 * gateway's own notification passed the verified webhook path, which usually happens a few
 * seconds after the browser arrives. So the page waits and looks again.
 *
 * The first arrival is a cross-site navigation, on which the browser does not send the
 * SameSite=Strict participant session. That first page reads nothing and moves the browser
 * to a clean address on this site; from there the session is present. Both steps are plain
 * page refreshes, so they work without scripts.
 */
export default async function PaymentReturnPage({ params, searchParams }: { params: Promise<{ orderId: string }>; searchParams: Promise<Query> }) {
  const orderId = parseUuidValue((await params).orderId);
  const wait = waitFrom(await searchParams);
  let step: ReturnStep = { show: "unavailable" };
  if (orderId) step = returnStep(orderId, wait, wait === null ? undefined : await loadOrder(orderId));
  let galleryHref: string | null = null;
  if (!("show" in step) || step.show !== "bounce") {
    const eventId = await signedInEventId().catch(() => null);
    galleryHref = eventId ? `/events/${eventId}/me` : null;
  }
  if ("go" in step) {
    const page = galleryHref ?? "/participant/orders";
    redirect(step.notice ? `${page}?n=${step.notice}` : page);
  }
  const back = galleryHref ? (
    <a className="button button-outline" href={galleryHref}>← Back to your photos</a>
  ) : (
    <a className="button button-outline" href="/participant/orders">Your orders</a>
  );
  return (
    <>
      <PublicHeader />
      <main className="directory-main" id="main-content" style={{ maxWidth: 560, padding: "32px 16px" }}>
        {step.show === "bounce" ? (
          <>
            <meta httpEquiv="refresh" content={`0;url=${step.next}`} />
            <h1>Returning from the payment page</h1>
            <p>One moment.</p>
            <a className="button" href={step.next}>Continue</a>
          </>
        ) : step.show === "confirming" ? (
          <>
            <meta httpEquiv="refresh" content={`${RETURN_POLL_SECONDS};url=${step.next}`} />
            <h1>Confirming your payment</h1>
            <p role="status">
              We are waiting for the payment provider to confirm. This usually takes a few seconds; the page
              moves on by itself.
            </p>
            <p className="muted">If you did not pay, nothing is charged and the order ends by itself.</p>
            <a className="button button-outline" href={step.next}>Check again now</a>
          </>
        ) : step.show === "still_confirming" ? (
          <>
            <h1>Still confirming your payment</h1>
            <p role="status">
              The payment provider has not confirmed yet. You can leave this page: if you paid, your photos unlock
              by themselves as soon as the confirmation arrives. If you did not pay, the order ends by itself and
              nothing is charged.
            </p>
            {back}
          </>
        ) : (
          <>
            <h1>Payment</h1>
            <p>This order is not available. Sign in again or go back to your photos.</p>
            {back}
          </>
        )}
      </main>
      <PublicFooter />
    </>
  );
}
