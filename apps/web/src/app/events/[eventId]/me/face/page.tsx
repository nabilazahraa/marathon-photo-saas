import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../../components/Flash.tsx";
import { parseUuid } from "../../../../../lib/ids.ts";
import { eventPageTarget, SELFIE_KEYS } from "../../../../../lib/legacy-redirect.ts";

export const dynamic = "force-dynamic";

/**
 * P4-010: selfie search now lives on the event page. This address stays so older links, emails
 * and redirects keep working; only the listed fixed query keys are carried over.
 */
export default async function FaceSearchPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  redirect(eventPageTarget(eventId, await searchParams, SELFIE_KEYS, "#selfie"));
}
