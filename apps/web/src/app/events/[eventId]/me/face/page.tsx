import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import type { SearchParams } from "../../../../../components/Flash.tsx";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import {
  CONSENT_KINDS,
  consentGranted,
  faceStage,
  readFaceFlash,
  type ConsentKind,
  type ConsentsView,
  type EnrollmentStatus,
  type FaceStage,
} from "../../../../../lib/face.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { participantFaceClient } from "../../../../../server/participant-face.ts";
import { agreeConsents, enrollSelfie, runSearch, withdrawConsent } from "./actions.ts";
import { ConsentStep } from "./ConsentStep.tsx";
import { PendingButton } from "./PendingButton.tsx";
import { SelfieForm } from "./SelfieForm.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Find your photos by selfie · Marathon Photo", robots: { index: false } };

// The consent wording is the recorded policy text: change it only with a new policy version.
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

const CLOSED_TEXT: Partial<Record<EnrollmentStatus, string>> = {
  revoked: "Your enrollment was withdrawn. To enrol again, contact the event organizer.",
  deletion_pending: "Your face template is being deleted. To enrol again, contact the event organizer.",
  deleted: "Your face template was deleted. To enrol again, contact the event organizer.",
};

const STEPS = ["Agree", "Selfie", "Your photos"] as const;

function currentStep(stage: FaceStage["stage"]): number | null {
  if (stage === "agree") return 0;
  if (stage === "selfie" || stage === "enrolling") return 1;
  if (stage === "ready") return 2;
  return null;
}

function agreedOn(view: ConsentsView, kind: ConsentKind): string | null {
  const recorded = view.consents.find((c) => c.consentKind === kind)?.recordedAt;
  const time = recorded ? Date.parse(recorded) : Number.NaN;
  if (Number.isNaN(time)) return null;
  return new Date(time).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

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
  const query = await searchParams;
  const flash = readFaceFlash(query);
  const stage = faceStage(view, enrollment);
  // The ready card already says the selfie is enrolled and shows the search result.
  const notice = stage.stage === "ready" && (flash.count !== null || query.n === "enrolled") ? null : flash.notice;
  const step = currentStep(stage.stage);
  const granted = CONSENT_KINDS.filter((kind) => consentGranted(view, kind));
  const gallery = `/events/${eventId}/me`;
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail face-page" id="main-content">
        <Link className="breadcrumb" href={gallery}>← Your photos</Link>
        <h1>Find your photos with a selfie</h1>
        <p className="face-lead">Agree to how we use your face, take one selfie, and we find the photos you are in.</p>

        {step !== null ? (
          <ol className="face-steps" aria-label="Progress">
            {STEPS.map((label, index) => (
              <li
                key={label}
                className={index < step ? "is-done" : index === step ? "is-current" : undefined}
                aria-current={index === step ? "step" : undefined}
              >
                <span className="face-step-mark" aria-hidden="true">{index < step ? "✓" : index + 1}</span>
                <span>
                  {label}
                  {index < step ? <span className="visually-hidden"> (done)</span> : null}
                </span>
              </li>
            ))}
          </ol>
        ) : null}

        {notice ? <p className="flash notice" role="status">{notice}</p> : null}
        {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}

        {stage.stage === "unavailable" ? (
          <section className="face-card">
            <h2>Selfie search is not available</h2>
            <p>Selfie search is not available for this event. You can still find your photos by bib number.</p>
            <Link className="button button-outline" href={gallery}>Back to your photos</Link>
          </section>
        ) : null}

        {stage.stage === "closed" ? (
          <section className="face-card">
            <h2>Your selfie</h2>
            <p>{CLOSED_TEXT[enrollment]}</p>
            <Link className="button button-outline" href={gallery}>Back to your photos</Link>
          </section>
        ) : null}

        {stage.stage === "agree" ? (
          <section className="face-card" aria-labelledby="agree-title">
            <h2 id="agree-title">Before we use your face</h2>
            <p className="face-card-lead">
              {enrollment === "active"
                ? "Your selfie is enrolled. To search the event photos, read this and tick the box."
                : "Please read each part and tick its box. Nothing is ticked for you, and you can withdraw at any time."}
            </p>
            <ConsentStep
              action={agreeConsents.bind(null, eventId)}
              policyVersion={view.currentPolicyVersion}
              items={stage.missing.map((kind) => ({
                kind,
                title: CONSENT_TEXT[kind].title,
                body: CONSENT_TEXT[kind].body,
                agree: CONSENT_TEXT[kind].agree,
              }))}
            />
          </section>
        ) : null}

        {stage.stage === "selfie" ? (
          <section className="face-card" aria-labelledby="selfie-title">
            <h2 id="selfie-title">Take your selfie</h2>
            <p className="face-card-lead">
              One clear picture of your face. We search the event photos as soon as it is enrolled, and the picture
              itself is not kept.
            </p>
            <SelfieForm key={flash.attempt ?? "first"} action={enrollSelfie.bind(null, eventId)} />
          </section>
        ) : null}

        {stage.stage === "enrolling" ? (
          <section className="face-card" aria-labelledby="selfie-title">
            <h2 id="selfie-title">Your selfie is being enrolled</h2>
            <p>This usually takes a few seconds.</p>
            <Link className="button button-outline" href={`/events/${eventId}/me/face`}>Check again</Link>
          </section>
        ) : null}

        {stage.stage === "ready" ? (
          <section className="face-card face-result" aria-labelledby="result-title">
            {flash.count === null ? (
              <>
                <h2 id="result-title">Selfie search is on</h2>
                <p>Your selfie is enrolled. The picture itself was not kept.</p>
              </>
            ) : flash.count === 0 ? (
              <div role="status">
                <h2 id="result-title">No matches yet</h2>
                <p>No published photos matched your face yet. You can search again when more photos are published.</p>
              </div>
            ) : (
              <div role="status">
                <h2 id="result-title">
                  {flash.count} photo{flash.count === 1 ? "" : "s"} matched your face
                </h2>
                <p>They now appear in your gallery.</p>
              </div>
            )}
            <div className="face-actions">
              {flash.count ? <Link className="button button-primary" href={gallery}>See your photos</Link> : null}
              <form action={runSearch.bind(null, eventId)}>
                <PendingButton
                  className={flash.count ? "secondary" : "button-primary"}
                  label={flash.count === null ? "Search event photos" : "Search again"}
                  pendingLabel="Searching…"
                />
              </form>
              {flash.count ? null : <Link className="button button-outline" href={gallery}>Back to your photos</Link>}
            </div>
          </section>
        ) : null}

        {granted.length > 0 ? (
          <details className="disclosure face-manage">
            <summary>Manage or withdraw your consent</summary>
            <div className="disclosure-body">
              <p>
                Withdrawing deletes your enrolled selfie face and hides your face matches. To enrol a selfie again
                afterwards, you would need to contact the event organizer.
              </p>
              {granted.map((kind) => {
                const date = agreedOn(view, kind);
                return (
                  <form key={kind} action={withdrawConsent.bind(null, eventId)} className="face-manage-row">
                    <input type="hidden" name="consentKind" value={kind} />
                    <input type="hidden" name="policyVersion" value={view.currentPolicyVersion} />
                    <p>
                      <strong>{CONSENT_TEXT[kind].title}</strong>
                      <span>{date ? `You agreed on ${date}.` : "You agreed to this."}</span>
                    </p>
                    <PendingButton className="secondary" label={CONSENT_TEXT[kind].withdraw} pendingLabel="Withdrawing…" />
                  </form>
                );
              })}
            </div>
          </details>
        ) : null}
      </main>
      <PublicFooter />
    </>
  );
}
