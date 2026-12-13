import { NextResponse } from "next/server";
import { ApiError } from "../../../../../../../../lib/api-client.ts";
import {
  exportFileName,
  ordersCsvHeader,
  ordersCsvLine,
  ordersQuery,
  parseSalesFilters,
  todayIn,
  type SalesOrderPage,
} from "../../../../../../../../lib/sales.ts";
import { requireEvent } from "../../../../../../../../server/staff.ts";

export const dynamic = "force-dynamic";

const EXPORT_PAGE = 100;
/** The API stops at offset 100,000, so the file holds at most 100,100 orders. Orders placed
 * while the file is built can shift a page by a row; download again for an exact copy. */
const EXPORT_MAX = 100_000;

/**
 * P5-014: the event's orders as CSV, with the sales page's filters. Billing capability is
 * checked here and again by the API, which leaves runner emails out for billing members.
 * Cells that a spreadsheet would run as formulas are written as text. Never cached.
 */
export async function GET(request: Request, { params }: { params: Promise<{ orgId: string; eventId: string }> }) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const url = new URL(request.url);
  const filters = parseSalesFilters(Object.fromEntries(url.searchParams));
  const showEmail = org.role === "owner" || org.role === "admin";
  const lines = [ordersCsvHeader(showEmail)];
  try {
    for (let offset = 0; offset <= EXPORT_MAX; offset += EXPORT_PAGE) {
      const page = await client.get<SalesOrderPage>(
        `/v1/organizer/events/${event.id}/sales/orders`,
        ordersQuery(filters, EXPORT_PAGE, offset),
      );
      for (const order of page.orders) lines.push(ordersCsvLine(order, showEmail));
      if (page.orders.length < EXPORT_PAGE || offset + EXPORT_PAGE >= page.total) break;
    }
  } catch (error) {
    if (error instanceof ApiError) {
      return new NextResponse(error.status === 503 ? "Export temporarily unavailable. Try again shortly." : "Export not available.", {
        status: error.status === 503 ? 503 : 404,
        headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store" },
      });
    }
    throw error;
  }
  const name = exportFileName(event.slug, filters, todayIn(event.timezoneName));
  // A byte-order mark so spreadsheet programs read names in UTF-8.
  return new NextResponse(`﻿${lines.join("\r\n")}\r\n`, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": `attachment; filename="${name}"`,
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
    },
  });
}
