import { NextResponse } from "next/server";
import { ApiError } from "../../../../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../../../../lib/ids.ts";
import { previewVariant, safeImageUrl, variantUrlPath, type PreviewUrl } from "../../../../../../../../../../lib/photo-library.ts";
import { requireEvent } from "../../../../../../../../../../server/staff.ts";

export const dynamic = "force-dynamic";

/**
 * Opens a staff preview (thumbnail or watermarked preview, never the original) for match
 * review. Signed URLs expire after two minutes, so one is minted each time the image loads (when
 * the reviewer opens the photo pop-up) instead of being embedded in the page. Review capability
 * (owner/admin) is checked by requireEvent and again
 * by the API.
 */
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ orgId: string; eventId: string; photoId: string; variant: string }> },
) {
  const { orgId, eventId, photoId: rawPhoto, variant: rawVariant } = await params;
  const photoId = parseUuid(rawPhoto);
  const variant = previewVariant(rawVariant);
  if (!photoId || !variant) return new NextResponse(null, { status: 404 });
  const { client, event } = await requireEvent(orgId, eventId, "review");
  try {
    const preview = await client.get<PreviewUrl>(variantUrlPath(event.id, photoId, variant));
    const url = safeImageUrl(preview.url);
    if (!url) return new NextResponse(null, { status: 502 });
    const response = NextResponse.redirect(url, 302);
    response.headers.set("Cache-Control", "private, no-store");
    response.headers.set("Referrer-Policy", "no-referrer");
    return response;
  } catch (error) {
    if (error instanceof ApiError) {
      return new NextResponse(error.status === 503 ? "Preview temporarily unavailable." : "Preview not ready yet.", {
        status: error.status === 503 ? 503 : 404,
        headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store" },
      });
    }
    throw error;
  }
}
