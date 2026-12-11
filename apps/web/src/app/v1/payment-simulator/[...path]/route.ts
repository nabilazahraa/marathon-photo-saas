import { relaySimulatorPost } from "../../../../lib/payment-simulator-relay.ts";

export const dynamic = "force-dynamic";

/** P5-012: the PayFast simulation's form posts, relayed to the API (development only). */
export async function POST(request: Request, { params }: { params: Promise<{ path: string[] }> }): Promise<Response> {
  return relaySimulatorPost(request, (await params).path, process.env, fetch);
}
