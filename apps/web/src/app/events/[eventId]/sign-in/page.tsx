import Link from "next/link";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { Icon } from "../../../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../../../components/PublicChrome.tsx";
import { ApiError } from "../../../../lib/api-client.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { participantCookiePolicy, unpackChallenge } from "../../../../lib/participant-auth.ts";
import type { PublicEvent } from "../../../../lib/types.ts";
import { currentParticipant } from "../../../../server/participant.ts";
import { publicClient } from "../../../../server/public-api.ts";
import { requestCode, verifyCode } from "./actions.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Find your photos · Marathon Photo" };

// Fixed messages only; nothing from the API response or the form is echoed back.
const ERRORS: Record<string, string> = {
  invalid: "Enter your bib number and the email address you registered with.",
  rate_limited: "Too many attempts. Wait a few minutes and try again.",
  unavailable: "Sign-in is not available right now. Try again later.",
  expired: "That code request has ended. Ask for a new code.",
  refused: "That code did not work. Check it and try again, or ask for a new code.",
};
const NOTICES: Record<string, string> = { signed_out: "You have signed out." };
const ERROR_ID = "sign-in-error";
/** Marks a field invalid and points it at the error message when that error is about it. */
function fieldError(active: boolean) {
  return active ? { "aria-invalid": true, "aria-describedby": ERROR_ID } : {};
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export default async function ParticipantSignInPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  let event: PublicEvent;
  try {
    event = await publicClient().get<PublicEvent>(`/v1/events/${eventId}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
  if (await currentParticipant(eventId)) redirect(`/events/${eventId}/me`);
  const query = await searchParams;
  const hasChallenge =
    unpackChallenge((await cookies()).get(participantCookiePolicy().challengeName)?.value, eventId) !== null;
  const codeStep = first(query.step) === "code" && hasChallenge;
  const errorKey = first(query.error) ?? "";
  const error = ERRORS[errorKey];
  const notice = NOTICES[first(query.notice) ?? ""];

  return (
    <>
      <PublicHeader />
      <main className="auth-main" id="main-content">
        <div className="auth-grid">
          <div className="auth-intro">
            <p className="eyebrow">RUNNER SIGN-IN</p>
            <h1>{event.name}</h1>
            <p>Sign in with your bib number and the email address you registered with.</p>
          </div>
          <div className="auth-panel">
            <span className="empty-icon" style={{ margin: 0 }}><Icon name="lock" size={26} /></span>
            <h2>{codeStep ? "Enter your code" : "Find your photos"}</h2>
            {notice ? <p className="flash notice" role="status">{notice}</p> : null}
            {error ? <p className="flash error" role="alert" id={ERROR_ID}>{error}</p> : null}
            {codeStep ? (
              <>
                <p>
                  If your bib and email match a registration, we have emailed you a 6-digit code.
                  It expires in 10 minutes and works once.
                </p>
                <form action={verifyCode.bind(null, eventId)} style={{ marginTop: 14 }}>
                  <label>
                    Sign-in code
                    <input
                      name="code"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9 \-]{6,9}"
                      maxLength={9}
                      required
                      autoFocus
                      {...fieldError(errorKey === "refused")}
                    />
                  </label>
                  <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                    Sign in <Icon name="arrow" size={17} />
                  </button>
                </form>
                <div className="auth-notice">
                  <p>
                    <strong>No email?</strong>Check spam, or{" "}
                    <Link href={`/events/${eventId}/sign-in`}>ask for a new code</Link>. A new code
                    replaces the old one.
                  </p>
                </div>
              </>
            ) : (
              <form action={requestCode.bind(null, eventId)} style={{ marginTop: 14 }}>
                <label>
                  Bib number
                  <input name="bibNumber" autoComplete="off" maxLength={64} required {...fieldError(errorKey === "invalid")} />
                </label>
                <label style={{ marginTop: 10 }}>
                  Registered email
                  <input name="email" type="email" autoComplete="email" maxLength={320} required {...fieldError(errorKey === "invalid")} />
                </label>
                <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                  Email me a code <Icon name="arrow" size={17} />
                </button>
              </form>
            )}
            <Link className="auth-back" href={`/events/${eventId}`}>← Back to the event</Link>
          </div>
        </div>
      </main>
      <PublicFooter />
    </>
  );
}
