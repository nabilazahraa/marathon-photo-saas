"use server";

import { redirect, unstable_rethrow } from "next/navigation";
import {
  FaceApiError,
  MAX_SELFIE_BYTES,
  SELFIE_TYPES,
  consentsBeforeSelfie,
  failureFor,
  parseConsentKind,
  parsePolicyVersion,
  type Failure,
} from "../../../../../lib/face.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { participantFaceClient } from "../../../../../server/participant-face.ts";

/**
 * P4-010: the selfie panel lives on the event page. Its flash codes use their own keys
 * (fn, fe, fc, fa) so they never mix with the order messages shown on the same page.
 */
function back(eventId: string, flash: { n?: string; e?: string; c?: number; a?: string } = {}): string {
  const query = new URLSearchParams();
  if (flash.n) query.set("fn", flash.n);
  if (flash.e) query.set("fe", flash.e);
  if (flash.c !== undefined) query.set("fc", String(flash.c));
  if (flash.a) query.set("fa", flash.a);
  const search = query.toString();
  return `/events/${eventId}${search ? `?${search}` : ""}#selfie`;
}

function failed(eventId: string, failure: Failure): never {
  redirect(back(eventId, { e: failure }));
}

async function client(eventId: string) {
  const id = parseUuid(eventId);
  if (!id) redirect("/");
  const face = await participantFaceClient(id);
  if (!face) redirect(`/events/${id}`);
  return { id, face };
}

/**
 * Withdraws one consent, from the manage section. Granting has no route here: a consent is
 * given only by ticking its box on the agreement step.
 */
export async function withdrawConsent(eventId: string, formData: FormData): Promise<void> {
  const { id, face } = await client(eventId);
  const kind = parseConsentKind(formData.get("consentKind"));
  const version = parsePolicyVersion(formData.get("policyVersion"));
  if (!kind || !version) failed(id, "invalid");
  try {
    await face.setConsent(kind, "withdrawn", version);
  } catch (error) {
    unstable_rethrow(error);
    failed(id, failureFor(error));
  }
  redirect(back(id, { n: "consent_withdrawn" }));
}

/**
 * Enrols the selfie and then runs the first search straight away, so the runner lands on
 * their result. The search is the same consent-checked API call as "Search again": without
 * the search consent it is refused and the page asks for it; any other search failure is
 * shown next to the enrolled notice, and the selfie stays enrolled.
 */
export async function enrollSelfie(eventId: string, formData: FormData): Promise<void> {
  const { id, face } = await client(eventId);
  // A refused selfie returns to the same page; the attempt value makes the form start afresh.
  const refused: (failure: Failure) => never = (failure) =>
    redirect(back(id, { e: failure, a: Date.now().toString(36) }));
  const file = formData.get("selfie");
  if (!(file instanceof File) || file.size === 0) refused("invalid");
  if (file.size > MAX_SELFIE_BYTES) refused("too_large");
  if (!(SELFIE_TYPES as readonly string[]).includes(file.type)) refused("invalid");
  // P4-010: the panel sends the ticked consents with the selfie. A selfie is enrolled only
  // when, after this request, both consents are granted: each one missing must be among the
  // boxes the runner ticked, or nothing is recorded or enrolled. Ticked consents are then
  // recorded first, as their own ledger entries; without them the API refuses the selfie.
  const ticked = formData.getAll("consent");
  const version = ticked.length > 0 ? parsePolicyVersion(formData.get("policyVersion")) : null;
  if (ticked.length > 0 && !version) refused("invalid");
  try {
    const missing = consentsBeforeSelfie(await face.consents(), ticked);
    if (!missing) refused("consent_unticked");
    for (const kind of missing) await face.setConsent(kind, "granted", version as string);
  } catch (error) {
    unstable_rethrow(error);
    refused(failureFor(error));
  }
  try {
    await face.enroll(new Uint8Array(await file.arrayBuffer()), file.type);
  } catch (error) {
    unstable_rethrow(error);
    refused(failureFor(error));
  }
  let count: number;
  try {
    count = (await face.search()).matchCount ?? 0;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof FaceApiError && error.reason === "consent_required") redirect(back(id, { n: "enrolled" }));
    redirect(back(id, { n: "enrolled", e: failureFor(error) }));
  }
  redirect(back(id, { n: "enrolled", c: count }));
}

export async function runSearch(eventId: string): Promise<void> {
  const { id, face } = await client(eventId);
  let count = 0;
  try {
    count = (await face.search()).matchCount ?? 0;
  } catch (error) {
    unstable_rethrow(error);
    failed(id, failureFor(error));
  }
  redirect(back(id, { n: "searched", c: count }));
}
