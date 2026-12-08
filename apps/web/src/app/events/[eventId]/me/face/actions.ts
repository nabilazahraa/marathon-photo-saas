"use server";

import { redirect, unstable_rethrow } from "next/navigation";
import {
  MAX_SELFIE_BYTES,
  SELFIE_TYPES,
  failureFor,
  parseConsentAction,
  parseConsentKind,
  parsePolicyVersion,
  type Failure,
  type Notice,
} from "../../../../../lib/face.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { participantFaceClient } from "../../../../../server/participant-face.ts";

function page(eventId: string): string {
  return `/events/${eventId}/me/face`;
}

function failed(eventId: string, failure: Failure): never {
  redirect(`${page(eventId)}?e=${failure}`);
}

async function client(eventId: string) {
  const id = parseUuid(eventId);
  if (!id) redirect("/");
  const face = await participantFaceClient(id);
  if (!face) redirect(`/events/${id}/sign-in`);
  return { id, face };
}

export async function changeConsent(eventId: string, formData: FormData): Promise<void> {
  const { id, face } = await client(eventId);
  const kind = parseConsentKind(formData.get("consentKind"));
  const action = parseConsentAction(formData.get("action"));
  const version = parsePolicyVersion(formData.get("policyVersion"));
  if (!kind || !action || !version) failed(id, "invalid");
  try {
    await face.setConsent(kind, action, version);
  } catch (error) {
    unstable_rethrow(error);
    failed(id, failureFor(error));
  }
  const notice: Notice = action === "granted" ? "consent_saved" : "consent_withdrawn";
  redirect(`${page(id)}?n=${notice}`);
}

export async function enrollSelfie(eventId: string, formData: FormData): Promise<void> {
  const { id, face } = await client(eventId);
  const file = formData.get("selfie");
  if (!(file instanceof File) || file.size === 0) failed(id, "invalid");
  if (file.size > MAX_SELFIE_BYTES) failed(id, "too_large");
  if (!(SELFIE_TYPES as readonly string[]).includes(file.type)) failed(id, "invalid");
  try {
    await face.enroll(new Uint8Array(await file.arrayBuffer()), file.type);
  } catch (error) {
    unstable_rethrow(error);
    failed(id, failureFor(error));
  }
  redirect(`${page(id)}?n=enrolled`);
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
  redirect(`${page(id)}?n=searched&c=${count}`);
}
