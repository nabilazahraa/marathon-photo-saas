import { cookies } from "next/headers";
import { relayCount } from "../../../lib/visit-relay.ts";
import { participantApi } from "../../../server/participant.ts";
import { SESSION_COOKIE } from "../../../server/session.ts";

export const dynamic = "force-dynamic";

/** P6-065: one more visit, event page or gallery today. Browsers with a staff session are left out. */
export async function POST(request: Request): Promise<Response> {
  return relayCount(request, { api: await participantApi(), staff: (await cookies()).has(SESSION_COOKIE) });
}
