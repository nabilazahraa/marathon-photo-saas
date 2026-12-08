import Link from "next/link";
import type { SearchParams } from "../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { describeOrderError, newOrderId, OrderApiError, readOrderFlash, type OrderList } from "../../../lib/orders.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { buyPackage, downloadPhoto, startCheckout } from "./actions.ts";
import { OrdersView } from "./OrdersView.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photo orders · Marathon Photo", robots: { index: false } };

export default async function ParticipantOrdersPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const orders = await participantOrdersClient();
  const flash = readOrderFlash(await searchParams);
  let list: OrderList | null = null;
  let signInError = flash.error;
  if (orders) {
    try {
      list = await orders.list();
    } catch (error) {
      // An expired or revoked session (or a closed gallery, which suspends it) shows the
      // sign-in prompt; any other failure is a server error page.
      if (!(error instanceof OrderApiError) || (error.status !== 401 && error.status !== 403)) throw error;
      signInError = describeOrderError(error);
    }
  }
  return (
    <>
      <PublicHeader />
      {orders && list ? (
        <OrdersView
          list={list}
          newOrderId={newOrderId()}
          notice={flash.notice}
          error={flash.error}
          buyPackage={buyPackage}
          startCheckout={startCheckout}
          entitlements={await orders.entitlements().catch(() => null)}
          downloadPhoto={downloadPhoto}
        />
      ) : (
        <main className="directory-main" id="main-content" style={{ maxWidth: 760, padding: "32px 16px" }}>
          <h1>Your photo orders</h1>
          {signInError ? <p className="flash error" role="alert">{signInError}</p> : null}
          <p>Sign in with the code we email to your registered address to see and buy your photos.</p>
          <Link className="button" href="/">Find your event</Link>
        </main>
      )}
      <PublicFooter />
    </>
  );
}
