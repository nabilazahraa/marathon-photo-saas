import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { parseUuid } from "../../../../lib/ids.ts";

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
  const query = await searchParams;
  const kept = new URLSearchParams();
  for (const [from, to] of [["step", "step"], ["error", "error"], ["notice", "notice"]] as const) {
    const value = query[from];
    if (typeof value === "string" && value.length <= 512) kept.set(to, value);
  }
  const search = kept.toString();
  redirect(`/events/${eventId}${search ? `?${search}` : ""}`);
}
