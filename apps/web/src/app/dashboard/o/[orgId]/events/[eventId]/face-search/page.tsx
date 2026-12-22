import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import { ConfirmDialog } from "../../../../../../../components/ConfirmDialog.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import { FACE_ATTESTATION_POINTS, FACE_ATTESTATION_VERSION } from "../../../../../../../lib/face-attestation.ts";
import {
  CLOSED_TEXT,
  RUNNER_CONSENTS,
  SWITCHES,
  TURN_OFF_CONFIRM,
  day,
  faceMode,
  lifecycle,
  standing,
  type FaceSettings,
} from "../../../../../../../lib/face-search-page.ts";
import type { PipelineProgress } from "../../../../../../../lib/photo-library.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { changeFaceSettings } from "./actions.ts";
import "./face.css";

/** The photo count is an extra: when it can't be read, its sentence is left out. */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

const Tick = () => (
  <svg className="hm-face-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3.5 3.5L15 7" /></svg>
);

/**
 * P6-032, from the approved round 28 boards (StaffEventFace-l8bw, StaffEventFaceOn-o10u,
 * StaffEventFaceStates-d2v6): where face search stands, what happens to face data from
 * confirming to deletion, then the one decision, beside what runners agree to. Display only:
 * the same settings read, the same four intents and field names, owners and admins only.
 */
export default async function FaceSearchPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  // Owner/admin only: other roles are refused before the settings are requested.
  const { client, org, event } = await requireEvent(orgId, eventId, "manage");
  const api = `/v1/organizer/events/${event.id}`;
  const [face, progress] = await Promise.all([
    load(client.get<FaceSettings>(`${api}/face-settings`)),
    optional(client.get<PipelineProgress>(`${api}/pipeline-progress`)),
  ]);
  const mode = faceMode(face);
  const timeZone = event.timezoneName;
  const acceptedPhotos = progress && Number.isInteger(progress.acceptedPhotoCount) ? progress.acceptedPhotoCount : null;
  const stand = standing(face, mode, { startsAt: event.startsAt, timeZone, now: new Date(), acceptedPhotos });
  const life = lifecycle(face, mode, { startsAt: event.startsAt, timeZone });
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  const points = (
    <ol className="hm-face-points">
      {FACE_ATTESTATION_POINTS.map((point) => (
        <li key={point}>{point}</li>
      ))}
    </ol>
  );

  return (
    <div className="hm hm-face">
      <p className="hm-face-lede">
        Lets a registered runner find their own photos with a selfie. Photos are scanned for faces only while it’s on,
        so turn it on before uploading.
      </p>

      <Flash params={await searchParams} />

      <section className="hm-face-stand" aria-labelledby="face-stand-title">
        <h2 id="face-stand-title" className="visually-hidden">Where face search stands</h2>
        <ul className={`hm-face-stand__row hm-face-stand__row--${stand.cells.length + 1}`}>
          {stand.cells.map((cell) => (
            <li key={cell.what} className={cell.key ? "hm-face-stand__c is-key" : "hm-face-stand__c"}>
              <span className="hm-face-stand__n">{cell.n}</span>
              <span className="hm-face-stand__what">{cell.what}</span>
              <span className="hm-face-stand__then">{cell.then}</span>
            </li>
          ))}
          <li className="hm-face-stand__proc">
            {stand.photos.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </li>
        </ul>
      </section>

      <div className="hm-face-cols">
        <div className="hm-face-main">
          {mode.kind === "closed" ? (
            <section className="hm-face-sec" aria-labelledby="face-off-title">
              <h2 id="face-off-title">Face search is off</h2>
              <p className="hm-face-note">{CLOSED_TEXT[mode.reason]}</p>
              {mode.reason === "turned-off" && face.deletionConfirmed ? (
                <p className="hm-face-note">Face data deletion is confirmed.</p>
              ) : null}
            </section>
          ) : (
            <section className="hm-face-sec" aria-labelledby="face-life-title">
              <h2 id="face-life-title">{life.title}</h2>
              <ol className="hm-face-life">
                {life.steps.map((step, index) => (
                  <li
                    key={step.title}
                    className={`hm-face-life__s hm-face-life__s--${step.state}`}
                    aria-current={step.state === "now" ? "step" : undefined}
                  >
                    <span className="hm-face-life__m" aria-hidden="true">
                      {step.state === "done" ? <Tick /> : <span>{index + 1}</span>}
                    </span>
                    <strong>{step.title}</strong>
                    <span className="hm-face-life__when">{step.when}</span>
                    <span className="hm-face-life__d">{step.text}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {mode.kind === "offer" ? (
            <section className="hm-face-sec" aria-labelledby="face-confirm-title">
              <div>
                <h2 id="face-confirm-title">Confirm to turn it on</h2>
                <p className="hm-face-note">
                  Owners and admins only. Fotosho records who confirmed which wording, and when. Wording version{" "}
                  {FACE_ATTESTATION_VERSION}.
                </p>
              </div>
              <form className="hm-face-attest" action={changeFaceSettings}>
                {ids}
                <input type="hidden" name="intent" value="on" />
                <p className="hm-face-attest__lead">On behalf of the event organizer, I confirm that:</p>
                {points}
                <label className="hm-face-tick">
                  <input type="checkbox" name="attest" value="yes" required /> I confirm the statement above for this event.
                </label>
                <div className="hm-face-go">
                  <button type="submit" className="hm-btn hm-btn--primary">Turn face search on</button>
                  <p>Runner selfie search opens at the same time; you can pause it later.</p>
                </div>
              </form>
            </section>
          ) : null}

          {mode.kind === "on" ? (
            <section className="hm-face-sec" aria-labelledby="face-change-title">
              <h2 id="face-change-title">Change face search</h2>
              <ul className="hm-face-ctl">
                <li>
                  {face.searchEnabled ? (
                    <div>
                      <strong>Pause runner selfie search</strong>
                      <p>Runners can’t search with a selfie until you reopen it. Photos that pass checks meanwhile are still scanned.</p>
                    </div>
                  ) : (
                    <div>
                      <strong>Reopen runner selfie search</strong>
                      <p>Runners can search with a selfie again.</p>
                    </div>
                  )}
                  <form action={changeFaceSettings}>
                    {ids}
                    <input type="hidden" name="intent" value={face.searchEnabled ? "search-off" : "search-on"} />
                    <button type="submit" className="hm-face-plain">
                      {face.searchEnabled ? "Pause runner selfie search" : "Reopen runner selfie search"}
                    </button>
                  </form>
                </li>
                <li className="hm-face-ctl--danger">
                  <div>
                    <strong>Turn face search off and delete face data</strong>
                    <p>
                      All this event’s face data is deleted, and face search can’t be turned on again for this event.
                      You’re asked to confirm first.
                    </p>
                  </div>
                  <form action={changeFaceSettings}>
                    {ids}
                    <input type="hidden" name="intent" value="off" />
                    <ConfirmDialog
                      label="Turn off and delete"
                      title={TURN_OFF_CONFIRM.title}
                      body={TURN_OFF_CONFIRM.body}
                      confirmLabel={TURN_OFF_CONFIRM.confirmLabel}
                      className="hm-face-plain hm-face-plain--danger"
                    />
                  </form>
                </li>
              </ul>
              <details className="hm-face-fold">
                <summary>
                  <svg className="hm-face-ico hm-face-fold__closed" viewBox="0 0 20 20" aria-hidden="true"><path d="m7 5 5 5-5 5" /></svg>
                  <svg className="hm-face-ico hm-face-fold__open" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 8 5 5 5-5" /></svg>
                  What was confirmed on {day(face.attestedAt, timeZone)}, version {face.attestationVersion ?? "—"}
                </summary>
                <div className="hm-face-fold__body">
                  {face.attestationVersion === FACE_ATTESTATION_VERSION ? (
                    <>
                      <p>On behalf of the event organizer, I confirm that:</p>
                      {points}
                    </>
                  ) : (
                    <p>This event was confirmed under an earlier wording, so its text isn’t shown here.</p>
                  )}
                </div>
              </details>
            </section>
          ) : null}
        </div>

        <div className="hm-face-side">
          <section className="hm-face-box" aria-labelledby="face-runners-title">
            <h2 id="face-runners-title">What runners agree to</h2>
            <p className="hm-face-note">
              Each runner sees these on their own page and ticks each one. Taking part is their choice; they can withdraw any time.
            </p>
            <dl className="hm-face-key">
              {RUNNER_CONSENTS.map((consent) => (
                <div key={consent.title}>
                  <dt>{consent.title}</dt>
                  <dd>“{consent.body}”</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="hm-face-box" aria-labelledby="face-switch-title">
            <h2 id="face-switch-title">What each switch does</h2>
            <dl className="hm-face-key">
              {SWITCHES.map((item) => (
                <div key={item.title}>
                  <dt>{item.title}</dt>
                  <dd>{item.text}</dd>
                </div>
              ))}
              <div>
                <dt>One runner’s face</dt>
                <dd>
                  To clear one runner’s enrolled face, use{" "}
                  <Link className="hm-link" href={`${base}/roster`} prefetch={false}>Runners<LinkPending /></Link>.
                </dd>
              </div>
            </dl>
          </section>
        </div>
      </div>
    </div>
  );
}
