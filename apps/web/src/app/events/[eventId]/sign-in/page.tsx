import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { parseUuid } from "../../../../lib/ids.ts";
import { eventPageTarget, SIGN_IN_KEYS } from "../../../../lib/legacy-redirect.ts";

export const dynamic = "force-dynamic";

/**
 * P4-010: runner sign-in now lives on the event page. This address stays so older links, emails
 * and redirects keep working; only the listed fixed query keys are carried over.
 */
export default async function ParticipantSignInPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  redirect(eventPageTarget(eventId, await searchParams, SIGN_IN_KEYS));
}
