/**
 * The organizer's face search attestation (P4-004 part 2). The API records who confirmed
 * which version; a new wording needs a new version on both sides (the API's
 * ATTESTATION_VERSION). Version 2026-12-07.1 approved by the project owner on 8 December 2026.
 */
export const FACE_ATTESTATION_VERSION = "2026-12-07.1";

export const FACE_ATTESTATION_POINTS: readonly string[] = [
  "We have told this event's registered runners that event photos are scanned for faces so that a runner can find their own photos with a selfie, and how long that face data is kept.",
  "Taking part is each runner's choice: a runner's photos are searched by face only after they upload a selfie and give their own consent, and they can withdraw.",
  "We are allowed to use this event's photos in this way.",
  "This event's face data is deleted when the gallery closes or 90 days after the event, whichever comes first. Turning face search off deletes it sooner and cannot be undone.",
];

export type FaceIntent = "on" | "search-on" | "search-off" | "off";

export interface FaceSettingsBody {
  indexingEnabled: boolean;
  searchEnabled: boolean;
  attestationVersion?: string;
}

/** The request for one dashboard action. Turning on needs the organizer's explicit tick. */
export function faceSettingsBody(intent: FaceIntent, attested: boolean): FaceSettingsBody {
  switch (intent) {
    case "on":
      if (!attested) throw new Error("attestation required");
      return { indexingEnabled: true, searchEnabled: true, attestationVersion: FACE_ATTESTATION_VERSION };
    case "search-on":
      return { indexingEnabled: true, searchEnabled: true };
    case "search-off":
      return { indexingEnabled: true, searchEnabled: false };
    case "off":
      return { indexingEnabled: false, searchEnabled: false };
  }
}
