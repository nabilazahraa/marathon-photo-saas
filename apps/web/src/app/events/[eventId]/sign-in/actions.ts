"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { FormError, text } from "../../../../lib/forms.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import {
  CHALLENGE_MAX_AGE_SECONDS,
  consumeSignInCode,
  normalizeCode,
  packChallenge,
  participantCookiePolicy,
  requestSignInCode,
  signOutParticipant,
  unpackChallenge,
} from "../../../../lib/participant-auth.ts";
import { participantApi } from "../../../../server/participant.ts";

// Redirects stay outside try blocks so Next.js control flow is never swallowed.

function signInPath(eventId: string, query: Record<string, string> = {}): string {
  const search = new URLSearchParams(query).toString();
  return `/events/${eventId}/sign-in${search ? `?${search}` : ""}`;
}

function eventFrom(value: string): string {
  const eventId = parseUuid(value);
  if (!eventId) redirect("/");
  return eventId;
}

export async function requestCode(rawEventId: string, form: FormData): Promise<never> {
  const eventId = eventFrom(rawEventId);
  const api = await participantApi();
  if (!api) redirect(signInPath(eventId, { error: "unavailable" }));
  let bibNumber: string;
  let email: string;
  try {
    bibNumber = text(form, "bibNumber", 64);
    email = text(form, "email", 320);
  } catch (error) {
    if (!(error instanceof FormError)) throw error;
    redirect(signInPath(eventId, { error: "invalid" }));
  }
  const outcome = await requestSignInCode(api, { eventId, bibNumber, email });
  if (!outcome.ok) redirect(signInPath(eventId, { error: outcome.reason }));
  const policy = participantCookiePolicy();
  (await cookies()).set(policy.challengeName, packChallenge(eventId, outcome.handle), {
    ...policy.options,
    maxAge: CHALLENGE_MAX_AGE_SECONDS,
  });
  redirect(signInPath(eventId, { step: "code" }));
}

export async function verifyCode(rawEventId: string, form: FormData): Promise<never> {
  const eventId = eventFrom(rawEventId);
  const api = await participantApi();
  if (!api) redirect(signInPath(eventId, { error: "unavailable" }));
  const policy = participantCookiePolicy();
  const jar = await cookies();
  // A code requested on another event's page is not used here.
  const handle = unpackChallenge(jar.get(policy.challengeName)?.value, eventId);
  if (!handle) redirect(signInPath(eventId, { error: "expired" }));
  const code = normalizeCode(form.get("code"));
  if (!code) redirect(signInPath(eventId, { step: "code", error: "refused" }));
  const outcome = await consumeSignInCode(api, handle, code);
  if (!outcome.ok) redirect(signInPath(eventId, { step: "code", error: outcome.reason }));
  jar.set(policy.challengeName, "", { ...policy.options, maxAge: 0 });
  jar.set(policy.sessionName, outcome.session, { ...policy.options, maxAge: outcome.maxAgeSeconds });
  redirect(`/events/${eventId}/me`);
}

export async function signOut(rawEventId: string): Promise<never> {
  const eventId = eventFrom(rawEventId);
  const policy = participantCookiePolicy();
  const jar = await cookies();
  const api = await participantApi();
  if (api) await signOutParticipant(api, jar.get(policy.sessionName)?.value);
  jar.set(policy.sessionName, "", { ...policy.options, maxAge: 0 });
  jar.set(policy.challengeName, "", { ...policy.options, maxAge: 0 });
  redirect(signInPath(eventId, { notice: "signed_out" }));
}
