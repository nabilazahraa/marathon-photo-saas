import {
  CONSENT_KINDS,
  consentGranted,
  faceStage,
  type ConsentKind,
  type ConsentsView,
  type EnrollmentStatus,
} from "../../../../../lib/face.ts";
import { enrollSelfie, runSearch, withdrawConsent } from "./actions.ts";
import { PendingButton } from "./PendingButton.tsx";
import { SelfieDisclosure } from "./SelfieDisclosure.tsx";
import { SelfieForm } from "./SelfieForm.tsx";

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

export interface FaceFlash {
  notice: string | null;
  error: string | null;
  count: number | null;
  attempt: string | null;
}

function agreedOn(view: ConsentsView, kind: ConsentKind): string | null {
  const recorded = view.consents.find((c) => c.consentKind === kind)?.recordedAt;
  const time = recorded ? Date.parse(recorded) : Number.NaN;
  if (Number.isNaN(time)) return null;
  return new Date(time).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

function consentItems(kinds: readonly ConsentKind[]) {
  return kinds.map((kind) => ({
    kind,
    title: CONSENT_TEXT[kind].title,
    body: CONSENT_TEXT[kind].body,
    agree: CONSENT_TEXT[kind].agree,
  }));
}

/**
 * P4-010: selfie search inside the runner's gallery, above the photos. Absent when face
 * search is off for the event. The consents and the selfie are given in one form; strong
 * matches then appear in the gallery below.
 */
export function SelfiePanel({
  eventId,
  view,
  enrollment,
  flash,
  fewPhotos,
  storageKey,
}: {
  eventId: string;
  view: ConsentsView;
  enrollment: EnrollmentStatus;
  flash: FaceFlash;
  /** Open by default when the runner has few or no photos. */
  fewPhotos: boolean;
  storageKey: string;
}) {
  const stage = faceStage(view, enrollment);
  if (stage.stage === "unavailable") return null;
  const granted = CONSENT_KINDS.filter((kind) => consentGranted(view, kind));
  const hasFlash = flash.notice !== null || flash.error !== null || flash.count !== null;
  const notice = stage.stage === "ready" && flash.count !== null ? null : flash.notice;
  return (
    <SelfieDisclosure
      storageKey={storageKey}
      defaultOpen={fewPhotos}
      pinned={hasFlash || stage.stage === "enrolling"}
      reveal={hasFlash}
      summary={
        <span>
          <strong>Missing some photos?</strong> Optional: find photos where your bib is hidden by searching with a selfie.
        </span>
      }
    >
      {notice ? <p className="flash notice" role="status">{notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}

      {stage.stage === "closed" ? <p>{CLOSED_TEXT[enrollment]}</p> : null}

      {stage.stage === "agree" && enrollment !== "active" ? (
        <SelfieForm
          key={flash.attempt ?? "first"}
          action={enrollSelfie.bind(null, eventId)}
          consent={{ policyVersion: view.currentPolicyVersion, items: consentItems(stage.missing) }}
          submitLabel="Find more photos"
        />
      ) : null}

      {/* The panel enrols a selfie only with both consents, so an enrolled face without the
          search consent comes only from outside this page. Withdrawing deletes the face. */}
      {stage.stage === "agree" && enrollment === "active" ? (
        <p>
          Selfie search is not turned on for your enrolled selfie. Withdraw your consent below to delete it; to enrol
          again, contact the event organizer.
        </p>
      ) : null}

      {stage.stage === "selfie" ? (
        <SelfieForm
          key={flash.attempt ?? "first"}
          action={enrollSelfie.bind(null, eventId)}
          submitLabel="Find more photos"
        />
      ) : null}

      {stage.stage === "enrolling" ? (
        <>
          <p>Your selfie is being enrolled. This usually takes a few seconds.</p>
          <a className="button button-outline" href={`/events/${eventId}#selfie`}>Check again</a>
        </>
      ) : null}

      {stage.stage === "ready" ? (
        <div className="face-result">
          <p role="status">
            {flash.count === null
              ? "Your selfie is enrolled. The picture itself was not kept."
              : flash.count === 0
                ? "No published photos matched your face yet. You can search again when more photos are published."
                : `${flash.count} photo${flash.count === 1 ? "" : "s"} matched your face. They are in your photos below.`}
          </p>
          <form action={runSearch.bind(null, eventId)}>
            <PendingButton
              className="secondary"
              label={flash.count === null ? "Search event photos" : "Search again"}
              pendingLabel="Searching…"
            />
          </form>
        </div>
      ) : null}

      {granted.length > 0 ? (
        <details className="disclosure face-manage">
          <summary>Manage or withdraw your consent</summary>
          <div className="disclosure-body">
            <p>
              Withdrawing deletes your enrolled selfie face and hides your face matches. Photos you paid for
              stay in your orders until the gallery closes. To enrol a selfie again afterwards, you would need to contact
              the event organizer.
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
    </SelfieDisclosure>
  );
}
