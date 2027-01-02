import { oneClickStop, stopPageFor } from "../../../lib/photo-email-stop.ts";
import { participantApi } from "../../../server/participant.ts";

export const dynamic = "force-dynamic";

/** P6-069: the address in the emails' List-Unsubscribe header. */
export async function POST(request: Request): Promise<Response> {
  return oneClickStop(request, await participantApi());
}

export function GET(request: Request): Response {
  return stopPageFor(request);
}
