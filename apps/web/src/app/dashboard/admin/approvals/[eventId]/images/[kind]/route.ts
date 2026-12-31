import { NextResponse } from "next/server";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { requireViewer } from "../../../../../../../server/staff.ts";

export const dynamic = "force-dynamic";
const TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

/** P6-067: the image that waits, or with ?current=1 the one runners see now, for the platform
 * admin. Streamed through the server so the access token stays there; never cached. */
export async function GET(request: Request, { params }: { params: Promise<{ eventId: string; kind: string }> }) {
  const { eventId, kind } = await params;
  const id = parseUuid(eventId);
  if (!id || (kind !== "logo" && kind !== "cover")) return new NextResponse(null, { status: 404 });
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) return new NextResponse(null, { status: 404 });
  const current = new URL(request.url).searchParams.get("current") === "1";
  try {
    const upstream = await client.getBinary(`/v1/admin/approvals/${id}/images/${kind}`, { current: current ? "true" : undefined });
    const type = (upstream.headers.get("content-type") ?? "").split(";")[0]?.trim() ?? "";
    if (!TYPES.has(type)) return new NextResponse(null, { status: 502 });
    return new NextResponse(upstream.body, {
      headers: { "Content-Type": type, "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" },
    });
  } catch (error) {
    if (error instanceof ApiError) return new NextResponse(null, { status: error.status === 503 ? 503 : 404 });
    throw error;
  }
}
