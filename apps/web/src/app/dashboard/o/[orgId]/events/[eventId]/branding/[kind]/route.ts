import { NextResponse } from "next/server";
import { ApiError } from "../../../../../../../../lib/api-client.ts";
import { requireEvent } from "../../../../../../../../server/staff.ts";

export const dynamic = "force-dynamic";
const TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

/** Streams a branding image through the server so the access token stays server-side. */
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ orgId: string; eventId: string; kind: string }> },
) {
  const { orgId, eventId, kind } = await params;
  if (kind !== "logo" && kind !== "cover") return new NextResponse(null, { status: 404 });
  const { client, event } = await requireEvent(orgId, eventId);
  try {
    const upstream = await client.getBinary(`/v1/organizer/events/${event.id}/branding/${kind}`);
    const type = (upstream.headers.get("content-type") ?? "").split(";")[0]?.trim() ?? "";
    if (!TYPES.has(type)) return new NextResponse(null, { status: 502 });
    return new NextResponse(upstream.body, {
      headers: {
        "Content-Type": type,
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    if (error instanceof ApiError) return new NextResponse(null, { status: error.status === 503 ? 503 : 404 });
    throw error;
  }
}
