import { proxyBranding } from "../../../../../lib/branding-proxy.ts";
import { publicClient } from "../../../../../server/public-api.ts";

export const dynamic = "force-dynamic";

/** A published event's logo or cover for runner pages (lib/branding-proxy.ts). */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ eventId: string; kind: string }> },
) {
  const { eventId, kind } = await params;
  return proxyBranding(
    (path, v) => publicClient().getBinary(path, { v }),
    eventId,
    kind,
    new URL(request.url).searchParams.get("v"),
  );
}
