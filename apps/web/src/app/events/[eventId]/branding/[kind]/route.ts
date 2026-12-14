import { NextResponse } from "next/server";
import { ApiError } from "../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { publicClient } from "../../../../../server/public-api.ts";

export const dynamic = "force-dynamic";
const TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const VERSION = /^[0-9a-f]{16}$/;
/** As the API: a versioned address never changes content; an unversioned one may. */
const IMMUTABLE = "public, max-age=31536000, immutable";
const SHORT = "public, max-age=300";

/**
 * A published event's logo or cover for runner pages, streamed from the public API. No
 * sign-in; drafts, archived events, a missing image and an unknown kind are all 404.
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ eventId: string; kind: string }> },
) {
  const { eventId: rawId, kind } = await params;
  const eventId = parseUuid(rawId);
  if (!eventId || (kind !== "logo" && kind !== "cover")) return new NextResponse(null, { status: 404 });
  const v = new URL(request.url).searchParams.get("v") ?? "";
  const version = VERSION.test(v) ? v : undefined;
  try {
    const upstream = await publicClient().getBinary(`/v1/events/${eventId}/branding/${kind}`, { v: version });
    const type = (upstream.headers.get("content-type") ?? "").split(";")[0]?.trim() ?? "";
    if (!TYPES.has(type)) return new NextResponse(null, { status: 502 });
    const immutable = version !== undefined && upstream.headers.get("cache-control") === IMMUTABLE;
    return new NextResponse(upstream.body, {
      headers: {
        "Content-Type": type,
        "Cache-Control": immutable ? IMMUTABLE : SHORT,
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    if (error instanceof ApiError) {
      return new NextResponse(null, {
        status: error.status === 503 ? 503 : 404,
        headers: { "Cache-Control": "public, max-age=60" },
      });
    }
    throw error;
  }
}
