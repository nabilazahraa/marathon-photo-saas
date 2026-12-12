import { NextResponse } from "next/server";
import { ApiError } from "../../../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import { requireEvent } from "../../../../../../../../../server/staff.ts";

export const dynamic = "force-dynamic";

interface CodeList { codes: Array<{ code: string; status: string }> }

/** P5-013: a coupon's codes as CSV for the organizer to hand out. Fetched through the server
 * so the access token stays server-side; never cached. */
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ orgId: string; eventId: string; couponId: string }> },
) {
  const { orgId, eventId, couponId } = await params;
  const id = parseUuid(couponId);
  if (!id) return new NextResponse(null, { status: 404 });
  const { client, event } = await requireEvent(orgId, eventId, "billing");
  try {
    const list = await client.get<CodeList>(`/v1/organizer/events/${event.id}/coupons/${id}/codes`);
    const rows = list.codes.filter((entry) => /^[A-Z0-9]{4,32}$/.test(entry.code) && /^[a-z]+$/.test(entry.status));
    const csv = ["code,status", ...rows.map((entry) => `${entry.code},${entry.status}`)].join("\r\n") + "\r\n";
    return new NextResponse(csv, {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": `attachment; filename="coupon-codes-${id.slice(0, 8)}.csv"`,
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    if (error instanceof ApiError) return new NextResponse(null, { status: error.status === 503 ? 503 : 404 });
    throw error;
  }
}
