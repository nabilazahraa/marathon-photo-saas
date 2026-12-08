import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import { readFaceFlash, type ConsentKind, type ConsentsView, type EnrollmentStatus } from "../../../../../lib/face.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { participantFaceClient } from "../../../../../server/participant-face.ts";
import { changeConsent, enrollSelfie, runSearch } from "./actions.ts";
import { SelfieForm } from "./SelfieForm.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Find your photos by selfie · Marathon Photo", robots: { index: false } };

const CONSENT_TEXT: Record<ConsentKind, { title: string; body: string; agree: string; withdraw: string }> = {
  face_enrollment: {
    title: "Enrol my selfie",
    agree: "I agree to enrol my selfie",
    withdraw: "Withdraw selfie consent",
    body:
      "We use your selfie to create a face template for this event only. The picture itself is " +
      "not kept. The template is deleted when you withdraw, when the gallery closes or 90 days " +
      "after the event, whichever comes first. You can enrol one selfie per registration.",
  },
  face_search: {
    title: "Search event photos with my face",
    agree: "I agree to face search",
    withdraw: "Withdraw face search consent",
    body:
      "We compare your enrolled face with this event's photos. Strong matches appear in your " +
      "gallery straight away; weak matches are dropped. Every search is recorded. You can " +
      "withdraw at any time, which hides your face matches and deletes your face template.",
  },
};

function consentOf(view: ConsentsView, kind: ConsentKind) {
  return view.consents.find((c) => c.consentKind === kind)?.action === "granted";
}

const ENROLLMENT_TEXT: Record<EnrollmentStatus, string> = {
  none: "No selfie enrolled yet.",
  pending: "Your selfie is being enrolled.",
  active: "Your selfie is enrolled.",
  revoked: "Your enrollment was withdrawn.",
  deletion_pending: "Your face template is being deleted.",
  deleted: "Your face template was deleted. To enrol again, contact the event organizer.",
};

export default async function FaceSearchPage({
  params,
  searchParams,
}: {
  params: Promise<{ eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const eventId = parseUuid((await params).eventId);
  if (!eventId) notFound();
  const face = await participantFaceClient(eventId);
  if (!face) redirect(`/events/${eventId}/sign-in`);
  const [view, enrollment] = await Promise.all([face.consents(), face.enrollment()]);
  const flash = readFaceFlash(await searchParams);
  const consentAction = changeConsent.bind(null, eventId);
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail" id="main-content" style={{ maxWidth: 760 }}>
        <Link className="breadcrumb" href={`/events/${eventId}/me`}>← Your photos</Link>
        <h1>Find your photos with a selfie</h1>
        {flash.notice ? <p className="flash" role="status">{flash.notice}</p> : null}
        {flash.count !== null ? (
          <p className="flash" role="status">
            {flash.count === 0 ? "No published photos matched your face yet." : `${flash.count} photo${flash.count === 1 ? "" : "s"} matched your face and appear in your gallery. `}
            {flash.count !== 0 ? <Link href={`/events/${eventId}/me`}>See your photos</Link> : null}
          </p>
        ) : null}
        {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
        {!view.faceSearchAvailable ? (
          <p>Selfie search is not available for this event. You can still find your photos by bib number.</p>
        ) : null}
        {(Object.keys(CONSENT_TEXT) as ConsentKind[]).map((kind) => {
          const granted = consentOf(view, kind);
          return (
            <section key={kind} className="consent-card" aria-labelledby={`consent-${kind}`}>
              <h2 id={`consent-${kind}`}>{CONSENT_TEXT[kind].title}</h2>
              <p>{CONSENT_TEXT[kind].body}</p>
              <form action={consentAction}>
                <input type="hidden" name="consentKind" value={kind} />
                <input type="hidden" name="policyVersion" value={view.currentPolicyVersion} />
                <input type="hidden" name="action" value={granted ? "withdrawn" : "granted"} />
                <button type="submit" className={granted ? "button-secondary" : undefined}>
                  {granted ? CONSENT_TEXT[kind].withdraw : CONSENT_TEXT[kind].agree}
                </button>
              </form>
            </section>
          );
        })}
        <section aria-labelledby="enrollment-title">
          <h2 id="enrollment-title">Your selfie</h2>
          <p>{ENROLLMENT_TEXT[enrollment]}</p>
          {view.faceSearchAvailable && consentOf(view, "face_enrollment") && enrollment === "none" ? (
            <SelfieForm action={enrollSelfie.bind(null, eventId)} />
          ) : null}
        </section>
        {view.faceSearchAvailable && consentOf(view, "face_search") && enrollment === "active" ? (
          <form action={runSearch.bind(null, eventId)} style={{ marginTop: 14 }}>
            <button type="submit">Search event photos</button>
          </form>
        ) : null}
      </main>
      <PublicFooter />
    </>
  );
}
