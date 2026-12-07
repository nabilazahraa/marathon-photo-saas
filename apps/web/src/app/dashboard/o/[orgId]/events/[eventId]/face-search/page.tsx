import ConfirmButton from "../../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { FACE_ATTESTATION_POINTS, FACE_ATTESTATION_VERSION } from "../../../../../../../lib/face-attestation.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { changeFaceSettings } from "./actions.ts";

interface FaceSettings {
  indexingEnabled: boolean;
  searchEnabled: boolean;
  attested: boolean;
  attestedAt: string | null;
  attestationVersion: string | null;
  turnedOffBefore: boolean;
  deleteAfter: string | null;
  deletionRequested: boolean;
  deletionConfirmed: boolean;
  canTurnOn: boolean;
  currentAttestationVersion: string;
}

function day(value: string | null): string {
  return value ? new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }) : "—";
}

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
  const face = await load(client.get<FaceSettings>(`/v1/organizer/events/${event.id}/face-settings`));
  const wordingCurrent = face.currentAttestationVersion === FACE_ATTESTATION_VERSION;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <Flash params={await searchParams} />
      <h2 style={{ marginTop: 0 }}>Face search</h2>
      <p className="section-note">
        With face search on, photos uploaded to this event are scanned for faces and a registered runner can find their
        own photos by uploading a selfie. Only photos uploaded while face search is on are scanned, so turn it on before
        uploading. It stays off until you confirm the statement below.
      </p>

      {face.indexingEnabled ? (
        <section className="card">
          <p>
            <strong>Face search is on.</strong> Confirmed on {day(face.attestedAt)} (statement version{" "}
            {face.attestationVersion}). Face data is deleted by {day(face.deleteAfter)} at the latest.
          </p>
          <p>Runner selfie search is {face.searchEnabled ? "open" : "paused"}.</p>
          <form className="field-row" action={changeFaceSettings}>
            {ids}
            <input type="hidden" name="intent" value={face.searchEnabled ? "search-off" : "search-on"} />
            <button type="submit" className="button-outline">
              {face.searchEnabled ? "Pause runner selfie search" : "Reopen runner selfie search"}
            </button>
          </form>
          <form className="field-row" action={changeFaceSettings}>
            {ids}
            <input type="hidden" name="intent" value="off" />
            <ConfirmButton confirm="Turn face search off for this event? All its face data will be deleted and face search cannot be turned on again for this event.">
              Turn face search off and delete face data
            </ConfirmButton>
          </form>
        </section>
      ) : face.canTurnOn && wordingCurrent ? (
        <form className="stack card" action={changeFaceSettings}>
          {ids}
          <input type="hidden" name="intent" value="on" />
          <p className="badge">Draft wording, version {FACE_ATTESTATION_VERSION}</p>
          <p>On behalf of the event organizer, I confirm that:</p>
          <ol>
            {FACE_ATTESTATION_POINTS.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ol>
          <label>
            <input type="checkbox" name="attest" value="yes" required /> I confirm the statement above for this event.
          </label>
          <button type="submit">Turn face search on</button>
        </form>
      ) : (
        <div className="empty-state compact">
          <h3>Face search is off</h3>
          <p>
            {face.turnedOffBefore || face.deletionRequested
              ? "Face search was turned off for this event and its face data is being deleted. It cannot be turned on again."
              : !wordingCurrent
                ? "The confirmation statement has changed. Refresh the page to see the current wording."
                : "Face search is not available for this event, for example because its gallery is closed or the 90-day face data period has passed."}
          </p>
          {face.deletionConfirmed ? <p>Face data deletion is confirmed.</p> : null}
        </div>
      )}
    </>
  );
}
