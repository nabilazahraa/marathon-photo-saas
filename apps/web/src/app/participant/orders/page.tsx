import Link from "next/link";
import type { SearchParams } from "../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { newOrderId, readOrderFlash } from "../../../lib/orders.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { buyPackage, downloadPhoto, startCheckout } from "./actions.ts";
import { OrdersView } from "./OrdersView.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Your photo orders · Marathon Photo", robots: { index: false } };

export default async function ParticipantOrdersPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const orders = await participantOrdersClient();
  const flash = readOrderFlash(await searchParams);
  return (
    <>
      <PublicHeader />
      {orders ? (
        <OrdersView
          list={await orders.list()}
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
          {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
          <p>Sign in with the code we email to your registered address to see and buy your photos.</p>
          <Link className="button" href="/">Find your event</Link>
        </main>
      )}
      <PublicFooter />
    </>
  );
}
