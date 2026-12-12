import "server-only";
import { ApiError, type ApiClient } from "../lib/api-client.ts";
import { parseUuid } from "../lib/ids.ts";
import { isMembershipRole, roleAllows } from "../lib/roles.ts";
import type { OrganizerEvent, OrganizationMembership } from "../lib/types.ts";
import { ETAG, MAX_FILES, MAX_FILE_BYTES, PART_BYTES, SHA256_BASE64, VALIDATION_CODES, type UploadBatch, type UploadCommand, type UploadSession, type UploadWindow, type SignedPart } from "../lib/upload-contract.ts";

const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const object = (v: unknown): Record<string, unknown> => {
  if (!v || typeof v !== "object" || Array.isArray(v)) throw new ApiError(422, "invalid");
  return v as Record<string, unknown>;
};
function requireValue(value: unknown): asserts value { if (!value) throw new ApiError(422, "invalid"); }
const identifier = (v: unknown) => { const id = parseUuid(v); requireValue(id); return id; };
const oneOf = <const T extends string>(v: unknown, choices: readonly T[]): T => { requireValue(choices.includes(v as T)); return v as T; };
const count = (v: unknown) => { requireValue(Number.isSafeInteger(v) && (v as number) >= 0); return v as number; };

/** Exact-key command validation: clients cannot select arbitrary paths, methods or bodies. */
export function parseUploadCommand(value: unknown): UploadCommand {
  const v = object(value);
  let keys: string[] = ["operation"];
  switch (v.operation) {
    case "window": break;
    case "createBatch": case "batch": case "completeBatch":
      identifier(v.batchId); keys.push("batchId");
      if (v.operation === "createBatch") requireValue(UUID4.test(String(v.batchId)));
      break;
    case "createSession":
      identifier(v.batchId); identifier(v.uploadId);
      requireValue(UUID4.test(String(v.uploadId)));
      requireValue(typeof v.sourceFilename === "string" && v.sourceFilename.length > 0 && v.sourceFilename.length <= 255 && !/[\x00-\x1f\x7f/\\]/.test(v.sourceFilename));
      keys.push("batchId", "uploadId", "sourceFilename"); break;
    case "session": case "abortUpload":
      identifier(v.uploadId); keys.push("uploadId"); break;
    case "signPart":
      identifier(v.uploadId); requireValue(Number.isInteger(v.partNumber) && (v.partNumber as number) >= 1 && (v.partNumber as number) <= 5);
      requireValue(Number.isInteger(v.contentLength) && (v.contentLength as number) >= 1 && (v.contentLength as number) <= PART_BYTES);
      requireValue(typeof v.checksumSha256 === "string" && SHA256_BASE64.test(v.checksumSha256));
      keys.push("uploadId", "partNumber", "contentLength", "checksumSha256"); break;
    case "completeUpload": {
      identifier(v.uploadId);
      requireValue(Array.isArray(v.parts) && v.parts.length >= 1 && v.parts.length <= 5);
      let previous = 0;
      for (const item of v.parts as unknown[]) {
        const p = object(item);
        requireValue(Object.keys(p).length === 3 && Number.isInteger(p.partNumber) && (p.partNumber as number) > previous && (p.partNumber as number) <= 5 && typeof p.etag === "string" && ETAG.test(p.etag) && typeof p.checksumSha256 === "string" && SHA256_BASE64.test(p.checksumSha256));
        previous = p.partNumber as number;
      }
      keys.push("uploadId", "parts"); break;
    }
    default: throw new ApiError(422, "invalid");
  }
  requireValue(Object.keys(v).length === keys.length && keys.every(k => Object.hasOwn(v, k)));
  return v as unknown as UploadCommand;
}

/** Explicit response projections prevent accidental upstream credential/key disclosure. */
export function sessionView(value: unknown): UploadSession {
  const v = object(value);
  requireValue(typeof v.expiresAt === "string" && Number.isFinite(Date.parse(v.expiresAt)));
  requireValue(v.completedAt === null || (typeof v.completedAt === "string" && Number.isFinite(Date.parse(v.completedAt))));
  requireValue((v.partSizeBytes ?? PART_BYTES) === PART_BYTES && (v.maxFileSizeBytes ?? MAX_FILE_BYTES) === MAX_FILE_BYTES);
  return {
    id: identifier(v.id), uploadBatchId: identifier(v.uploadBatchId),
    status: oneOf(v.status, ["initiated", "uploading", "completed", "aborted", "expired"]),
    expiresAt: v.expiresAt as string, completedAt: v.completedAt as string | null,
    partSizeBytes: PART_BYTES, maxFileSizeBytes: MAX_FILE_BYTES,
    validationStatus: v.validationStatus == null ? null : oneOf(v.validationStatus, ["pending", "accepted", "rejected", "duplicate", "failed"]),
    validationErrorCode: v.validationErrorCode == null ? null : oneOf(v.validationErrorCode, VALIDATION_CODES),
  };
}
export function batchView(value: unknown, eventId: string, batchId: string): UploadBatch {
  const v = object(value);
  requireValue(identifier(v.id) === batchId && identifier(v.eventId) === eventId && Array.isArray(v.sessions) && v.sessions.length <= MAX_FILES);
  const sessions = (v.sessions as unknown[]).map(sessionView);
  requireValue(sessions.every(s => s.uploadBatchId === batchId) && new Set(sessions.map(s => s.id)).size === sessions.length);
  return { id: batchId, eventId, status: oneOf(v.status, ["uploading", "processing", "completed", "failed"]), originalCount: count(v.originalCount), validationPendingCount: count(v.validationPendingCount ?? 0), rejectedCount: count(v.rejectedCount ?? 0), duplicateCount: count(v.duplicateCount ?? 0), validationFailedCount: count(v.validationFailedCount ?? 0), sessions };
}
function windowView(value: unknown, eventId: string): UploadWindow {
  const v = object(value); requireValue(identifier(v.eventId) === eventId && typeof v.isOpen === "boolean");
  return { eventId, isOpen: v.isOpen as boolean };
}

export interface UploadScope { orgId: string; eventId: string }
export async function authorizeUploadScope(client: ApiClient, scope: UploadScope): Promise<void> {
  identifier(scope.orgId); identifier(scope.eventId);
  const memberships = await client.get<{ items: OrganizationMembership[] }>("/v1/organizer/organizations");
  if (!memberships.items.some(m => m.organizationId === scope.orgId && isMembershipRole(m.role) && roleAllows(m.role, "upload"))) throw new ApiError(403, "permission");
  // The API checks active identity, tenant and, for photographers, the photographer
  // assignment; owners and admins upload to any event of their organization (P4-009).
  const event = await client.get<OrganizerEvent>(`/v1/organizer/events/${scope.eventId}`);
  if (event.id !== scope.eventId || event.organizationId !== scope.orgId) throw new ApiError(404, "permission");
}
async function dispatch(client: ApiClient, eventId: string, c: UploadCommand): Promise<unknown> {
  const base = `/v1/organizer/events/${eventId}`;
  if (c.operation === "window") return windowView(await client.get(`${base}/upload-window`), eventId);
  if (c.operation === "batch" || c.operation === "createBatch" || c.operation === "completeBatch") {
    const result = c.operation === "batch" ? await client.get(`${base}/upload-batches/${c.batchId}`)
      : c.operation === "createBatch" ? await client.send("POST", `${base}/upload-batches`, { body: { batchId: c.batchId } })
      : await client.send("POST", `${base}/upload-batches/${c.batchId}/complete`);
    return batchView(result, eventId, c.batchId);
  }
  if (c.operation === "signPart") {
    const v = object(await client.send("POST", `${base}/uploads/${c.uploadId}/parts`, { body: { partNumber: c.partNumber, contentLength: c.contentLength, checksumSha256: c.checksumSha256 } }));
    requireValue(v.partNumber === c.partNumber && typeof v.url === "string" && Number.isInteger(v.expiresIn) && (v.expiresIn as number) > 0 && (v.expiresIn as number) <= 900);
    const url = new URL(v.url as string);
    requireValue(url.protocol === "https:" && !url.username && !url.password && !url.hash);
    return { partNumber: v.partNumber, url: v.url, expiresIn: v.expiresIn } as SignedPart;
  }
  let result: unknown;
  if (c.operation === "createSession") result = await client.send("POST", `${base}/upload-batches/${c.batchId}/sessions`, { body: { uploadId: c.uploadId, sourceFilename: c.sourceFilename } });
  else if (c.operation === "session") result = await client.get(`${base}/uploads/${c.uploadId}`);
  else if (c.operation === "abortUpload") result = await client.send("POST", `${base}/uploads/${c.uploadId}/abort`);
  else result = await client.send("POST", `${base}/uploads/${c.uploadId}/complete`, { body: { parts: c.parts } });
  const view = sessionView(result);
  requireValue(view.id === c.uploadId && (c.operation !== "createSession" || view.uploadBatchId === c.batchId));
  return view;
}

async function smallJson(request: Request): Promise<unknown> {
  if (!request.body) throw new ApiError(422, "invalid");
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = []; let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read(); if (done) break;
      size += value.length;
      if (size > 4096) { await reader.cancel(); throw new ApiError(413, "invalid"); }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try { return JSON.parse(new TextDecoder().decode(bytes)) as unknown; }
  catch { throw new ApiError(422, "invalid"); }
}
export interface ControlDependencies {
  origin: string | null;
  client: () => Promise<ApiClient | null>;
}
/** All operations, including reads, use same-origin POST + JSON, without redirects. */
export async function handleUploadControl(request: Request, scope: UploadScope, deps: ControlDependencies): Promise<Response> {
  const headers = { "Cache-Control": "no-store, private", "Pragma": "no-cache", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff" };
  try {
    if (request.method !== "POST") throw new ApiError(405, "invalid");
    if (!deps.origin || new URL(request.url).origin !== deps.origin || request.headers.get("origin") !== deps.origin || (request.headers.has("sec-fetch-site") && request.headers.get("sec-fetch-site") !== "same-origin")) throw new ApiError(403, "permission");
    if (request.headers.get("content-type")?.split(";")[0]?.trim() !== "application/json") throw new ApiError(415, "invalid");
    identifier(scope.orgId); identifier(scope.eventId);
    const command = parseUploadCommand(await smallJson(request));
    const client = await deps.client();
    if (!client) throw new ApiError(401, "authentication");
    await authorizeUploadScope(client, scope);
    return Response.json(await dispatch(client, scope.eventId, command), { headers });
  } catch (error) {
    const status = error instanceof ApiError ? error.status : 503;
    const code = status === 401 ? "authentication" : status === 403 || status === 404 ? "permission" : status === 409 ? "conflict" : [400, 413, 415, 422, 405].includes(status) ? "invalid" : "unavailable";
    return Response.json({ error: code }, { status: [400, 401, 403, 404, 405, 409, 413, 415, 422, 503].includes(status) ? status : 503, headers });
  }
}
