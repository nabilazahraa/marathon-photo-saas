"use server";

import { parseAmount } from "../../../../../../lib/money.ts";
import { savePrices } from "../../../../../../lib/price-save.ts";
import {
  FormError,
  currency,
  email,
  integer,
  localDateTime,
  oneOf,
  optionalInteger,
  optionalText,
  slug,
  text,
} from "../../../../../../lib/forms.ts";
import { ApiError, createApiClient } from "../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../lib/ids.ts";
import { nextSortOrder } from "../../../../../../lib/races.ts";
import { STAFF_EVENT_ROLES, parsePerson, type StaffEventRole } from "../../../../../../lib/event-staff.ts";
import { refusalFor, type BatchResult, type PhotoEmailBatch } from "../../../../../../lib/photo-emails.ts";
import { impactToken, importDecision, rosterPath } from "../../../../../../lib/roster.ts";
import type { ImportBatch, Page, Race, Registration } from "../../../../../../lib/types.ts";
import { currentSession } from "../../../../../../server/session.ts";
import { act, apiBaseUrl, staffClient } from "../../../../../../server/staff.ts";

const MAX_CSV_BYTES = 5 * 1024 * 1024;
const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;

/** Hidden ids are untrusted; they only shape the API path, which the API authorizes. */
function scope(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}` : "/dashboard";
  return { orgId, eventId, base, api: `/v1/organizer/events/${eventId ?? "invalid"}` };
}

function requireIds(s: ReturnType<typeof scope>): string {
  if (!s.orgId || !s.eventId) throw new FormError("event is invalid");
  return s.eventId;
}

function id(form: FormData, name: string): string {
  const value = parseUuid(form.get(name));
  if (!value) throw new FormError(`${name} is invalid`);
  return value;
}

export async function updateEvent(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/details`, async () => {
    requireIds(s);
    const timezoneName = text(form, "timezoneName", 64);
    // The brand colour is saved on the Branding tab (saveBrandColor), not here.
    const body = {
      name: text(form, "name"),
      slug: slug(form, "slug"),
      timezoneName,
      startsAt: localDateTime(form, "startsAt", timezoneName),
      locationLabel: optionalText(form, "locationLabel"),
    };
    await (await staffClient()).send("PATCH", s.api, { body });
    return "saved";
  });
}

export async function changeEventStatus(form: FormData) {
  const s = scope(form);
  await act(
    s.base,
    async () => {
      requireIds(s);
      const status = oneOf(form, "status", ["draft", "published", "archived"] as const);
      await (await staffClient()).send("POST", `${s.api}/status`, { body: { status } });
      return "status_changed";
    },
    "transition",
  );
}

/** Longer than one request for emails takes (about ten seconds), shorter than the gateway waits. */
const EMAIL_TIMEOUT_MS = 28_000;

/**
 * P6-069: tells the next runners that their photos are ready, until `upTo` of the event were told.
 * The Overview calls it again and again until the API says that the run is done, so it answers
 * instead of redirecting. The API checks every value.
 */
export async function sendPhotoEmails(eventId: string, upTo: number, retryBefore: string | null): Promise<BatchResult> {
  const id = parseUuid(eventId);
  if (!id) return { ok: false, why: "refused" };
  try {
    const current = await currentSession();
    if (!current) return { ok: false, why: "ended" };
    const client = createApiClient({ baseUrl: apiBaseUrl(), token: current.session.accessToken, timeoutMs: EMAIL_TIMEOUT_MS });
    const batch = await client.send<PhotoEmailBatch>("POST", `/v1/organizer/events/${id}/photo-emails/batches`, { body: { upTo, retryBefore } });
    return { ok: true, batch };
  } catch (error) {
    return { ok: false, why: refusalFor(error instanceof ApiError ? error.status : null) };
  }
}

const BRAND_COLOR = /^#[0-9A-Fa-f]{6}$/;

/** The event's brand colour alone (empty clears it: runner pages then use the fotosho indigo). */
export async function saveBrandColor(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/details/branding`, async () => {
    requireIds(s);
    const color = optionalText(form, "brandPrimaryColor", 7);
    if (color !== null && !BRAND_COLOR.test(color)) throw new FormError("brand colour is invalid");
    await (await staffClient()).send("PATCH", s.api, { body: { brandPrimaryColor: color } });
    return "saved";
  });
}

/** Runners stop seeing the logo or cover. */
export async function removeBranding(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/details/branding`, async () => {
    requireIds(s);
    const kind = oneOf(form, "kind", ["logo", "cover"] as const);
    await (await staffClient()).send("DELETE", `${s.api}/branding/${kind}`);
    return "branding_removed";
  });
}

export async function uploadBranding(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/details/branding`, async () => {
    requireIds(s);
    const kind = oneOf(form, "kind", ["logo", "cover"] as const);
    const file = form.get("file");
    if (!(file instanceof File) || file.size === 0) throw new FormError("file is required");
    if (file.size > MAX_IMAGE_BYTES) throw new FormError("file is too large", "image_too_large");
    if (!(IMAGE_TYPES as readonly string[]).includes(file.type)) throw new FormError("file type", "image_type");
    try {
      await (await staffClient()).send("PUT", `${s.api}/branding/${kind}`, {
        raw: { data: await file.arrayBuffer(), contentType: file.type },
      });
    } catch (error) {
      // The API decodes and re-encodes the image; 422 means it could not be read or is over its limits.
      if (error instanceof ApiError && error.status === 422) throw new FormError("image", "image_unreadable");
      if (error instanceof ApiError && error.status === 413) throw new FormError("image", "image_too_large");
      if (error instanceof ApiError && error.status === 415) throw new FormError("image", "image_type");
      throw error;
    }
    return "branding_uploaded";
  });
}

export async function createRace(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/races`, async () => {
    requireIds(s);
    const body = {
      code: slug(form, "code", 40),
      name: text(form, "name", 120),
      distanceM: optionalInteger(form, "distanceM", 1, 1_000_000),
      sortOrder: optionalInteger(form, "sortOrder", -10_000, 10_000) ?? 0,
    };
    await (await staffClient()).send("POST", `${s.api}/races`, { body });
    return "created";
  });
}

export async function updateRace(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/races`, async () => {
    requireIds(s);
    const raceId = id(form, "raceId");
    const body = {
      name: text(form, "name", 120),
      distanceM: optionalInteger(form, "distanceM", 1, 1_000_000),
      sortOrder: integer(form, "sortOrder", -10_000, 10_000),
      status: oneOf(form, "status", ["active", "archived"] as const),
    };
    await (await staffClient()).send("PATCH", `${s.api}/races/${raceId}`, { body });
    return "saved";
  });
}

export async function createCheckpoint(form: FormData) {
  const s = scope(form);
  await act(
    `${s.base}/races`,
    async () => {
      requireIds(s);
      const raceId = id(form, "raceId");
      const name = text(form, "name", 120);
      const distanceM = optionalInteger(form, "distanceM", 0, 1_000_000);
      const client = await staffClient();
      // P6-022 (round 18): a new checkpoint goes at the end of its race's list, read fresh here
      // rather than from the page, so a stale page still adds it last.
      const races = await client.get<Page<Race>>(`${s.api}/races`);
      const race = races.items.find((item) => item.id === raceId);
      const body = { name, distanceM, sortOrder: nextSortOrder(race?.checkpoints ?? []) };
      await client.send("POST", `${s.api}/races/${raceId}/checkpoints`, { body });
      return "created";
    },
    "transition",
  );
}

export async function updateCheckpoint(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/races`, async () => {
    requireIds(s);
    const checkpointId = id(form, "checkpointId");
    const body = {
      name: text(form, "name", 120),
      distanceM: optionalInteger(form, "distanceM", 0, 1_000_000),
      sortOrder: integer(form, "sortOrder", -10_000, 10_000),
      status: oneOf(form, "status", ["active", "archived"] as const),
    };
    await (await staffClient()).send("PATCH", `${s.api}/checkpoints/${checkpointId}`, { body });
    return "saved";
  });
}

export async function importRoster(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/roster`, async () => {
    requireIds(s);
    const file = form.get("file");
    if (!(file instanceof File) || file.size === 0) throw new FormError("file is required");
    // P6-023: a file over 5 MB says so (round 19), whether this check or the API's finds it.
    if (file.size > MAX_CSV_BYTES) throw new FormError("file is too large", "roster_too_large");
    let batch: ImportBatch;
    try {
      batch = await (await staffClient()).send<ImportBatch>(
        "POST",
        `${s.api}/registrations/imports`,
        { raw: { data: await file.arrayBuffer(), contentType: "text/csv" } },
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 413) throw new FormError("file is too large", "roster_too_large");
      throw error;
    }
    return {
      notice: batch.status === "uploaded" ? "import_validated" : "import_failed",
      path: `${s.base}/roster?import=${batch.id}`,
    };
  });
}

export async function finishImport(form: FormData) {
  const s = scope(form);
  const importId = parseUuid(form.get("importId"));
  await act(`${s.base}/roster${importId ? `?import=${importId}` : ""}`, async () => {
    requireIds(s);
    if (!importId) throw new FormError("import is invalid");
    const intent = oneOf(form, "intent", ["commit", "discard"] as const);
    // P4-009: the commit names the preview it confirms; the API refuses it if the roster changed.
    const impact = intent === "commit" ? impactToken(form.get("impact")) : null;
    if (intent === "commit" && !impact) throw new FormError("impact is invalid");
    const { path, query } = importDecision(s.api, importId, intent, impact);
    await (await staffClient()).send("POST", path, { query });
    return {
      notice: intent === "commit" ? "committed" : "discarded",
      path: `${s.base}/roster?import=${importId}`,
    };
  }, "import_conflict");
}

/** P4-009: add one runner by hand; the API applies the roster import rules. */
export async function addRegistration(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/roster#add-runner`, async () => {
    requireIds(s);
    const body = {
      bibNumber: text(form, "bibNumber", 32),
      email: email(form, "email"),
      displayName: optionalText(form, "displayName", 200),
      raceCategory: optionalText(form, "raceCategory", 120),
      status: oneOf(form, "status", ["active", "withdrawn"] as const),
    };
    const created = await (await staffClient()).send<Registration>("POST", `${s.api}/registrations`, { body });
    // Show the new runner: search the roster for its bib.
    return { notice: "runner_added", path: rosterPath(s.base, { q: created.bibNumber }) };
  }, "bib_taken");
}

/** P4-004: correct a runner's roster email. The API voids their codes and sessions. */
export async function changeRegistrationEmail(form: FormData) {
  const s = scope(form);
  // Stay on the roster page the form came from, with its search, page and open runner (P6-023).
  await act(rosterPath(s.base, { cursor: form.get("cursor"), q: form.get("q"), runner: form.get("runner") }), async () => {
    requireIds(s);
    const registrationId = id(form, "registrationId");
    const body = { email: email(form, "email") };
    await (await staffClient()).send("PUT", `${s.api}/registrations/${registrationId}/email`, { body });
    return "email_changed";
  });
}

/** Clears a runner's enrolled face on their request; consent and found photos stay. */
export async function clearFaceEnrollment(form: FormData) {
  const s = scope(form);
  await act(rosterPath(s.base, { cursor: form.get("cursor"), q: form.get("q"), runner: form.get("runner") }), async () => {
    requireIds(s);
    const registrationId = id(form, "registrationId");
    const result = await (await staffClient()).send<{ facesCleared: number; searchesStopped: number }>(
      "POST",
      `${s.api}/registrations/${registrationId}/face-enrollment/clear`,
    );
    return result.facesCleared > 0 || result.searchesStopped > 0 ? "face_cleared" : "face_none";
  });
}

/**
 * P6-024 (round 20): no event-role select. Photographers are added with the photographer
 * event role and everyone else as "viewer"; the API's authorize_event gives manager, editor
 * and viewer the same access, and it still refuses a role that does not match the person.
 * A 422 here means their organization role changed since the page loaded.
 */
async function saveAssignment(api: string, membershipId: string, eventRole: StaffEventRole, status: "active" | "revoked") {
  try {
    await (await staffClient()).send("PUT", `${api}/staff/${membershipId}`, { body: { eventRole, status } });
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) throw new FormError("role changed", "stale");
    throw error;
  }
}

export async function addStaff(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/staff`, async () => {
    requireIds(s);
    const person = parsePerson(form.get("person"));
    if (!person) throw new FormError("person is invalid");
    await saveAssignment(s.api, person.membershipId, person.eventRole, "active");
    return { notice: "saved", path: `${s.base}/staff?added=${person.membershipId}` };
  });
}

export async function removeStaff(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/staff`, async () => {
    requireIds(s);
    const membershipId = id(form, "membershipId");
    await saveAssignment(s.api, membershipId, oneOf(form, "eventRole", STAFF_EVENT_ROLES), "revoked");
    return { notice: "saved", path: `${s.base}/staff?removed=${membershipId}` };
  });
}

export async function updatePricing(form: FormData) {
  const s = scope(form);
  await act(`${s.base}/pricing`, async () => {
    requireIds(s);
    // One currency for the event's price list; each product is offered when ticked, at an
    // amount typed in the currency's main unit (500 = PKR 500.00).
    const code = currency(form, "currency");
    const price = (prefix: string) => {
      if (form.get(`${prefix}Offered`) !== "on") return null;
      const raw = form.get(`${prefix}Amount`);
      const minor = parseAmount(typeof raw === "string" ? raw : "");
      if (minor === null) throw new FormError("price is required", "price_missing");
      if (minor === "invalid") throw new FormError("price is invalid", "price_format");
      if (minor === "too_large") throw new FormError("price is too large", "price_too_large");
      return { priceMinor: minor, currency: code };
    };
    const body = { singlePhoto: price("singlePhoto"), allEventPhotos: price("allEventPhotos") };
    // While selling is on, a new currency also moves selling to it (see savePrices).
    return savePrices(await staffClient(), s.api, body, code);
  });
}
