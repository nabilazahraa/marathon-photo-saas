import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ApiError, createApiClient } from "../src/lib/api-client.ts";
import { parseUuid } from "../src/lib/ids.ts";
import {
  allowanceLabel,
  libraryPath,
  matchesPath,
  parseCorrectionForm,
  parseDeletionForm,
  parseDeleteAllForm,
  deleteAllPhotos,
  parsePublicationForm,
  photoDeletionPath,
  parseReviewForm,
  previewVariant,
  publicationFilter,
  registrationByBibPath,
  busyRetrier,
  reviewPhotoHref,
  reviewReturnPath,
  parseBibSearch,
  safeImageUrl,
  shouldRequestThumbnail,
  thumbnailPath,
  variantUrlPath,
} from "../src/lib/photo-library.ts";
import { eventNav, roleAllows } from "../src/lib/roles.ts";

const EVENT = "20000000-0000-4000-8000-000000000001";
const PHOTO = "30000000-0000-4000-8000-000000000001";
const MATCH = "40000000-0000-4000-8000-000000000001";
const TOKEN = "a".repeat(64);

function form(fields: Record<string, string | string[]>): FormData {
  const data = new FormData();
  for (const [key, value] of Object.entries(fields)) {
    for (const item of Array.isArray(value) ? value : [value]) data.append(key, item);
  }
  return data;
}

describe("organizer photo library", () => {
  it("is owner/admin only in navigation; photographers never see review, roster or usage", () => {
    for (const role of ["owner", "admin"] as const) assert.ok(roleAllows(role, "review"));
    for (const role of ["billing", "photographer", "viewer"] as const) assert.equal(roleAllows(role, "review"), false);
    const photographer = eventNav("photographer", "/e").map((i) => i.href);
    assert.deepEqual(photographer.filter((h) => /photos|review|roster|pricing/.test(h)), []);
    assert.ok(eventNav("owner", "/e").some((i) => i.href === "/e/photos"));
  });

  it("keeps API paths separate from filters and cursors", () => {
    assert.equal(publicationFilter("published"), "published");
    assert.equal(publicationFilter("deleted"), null);
    assert.equal(libraryPath(EVENT), `/v1/organizer/events/${EVENT}/photos`);
    assert.equal(matchesPath(EVENT), `/v1/organizer/events/${EVENT}/matches`);
    assert.equal(registrationByBibPath(EVENT), `/v1/organizer/events/${EVENT}/registrations`);
  });

  it("loads initial and filtered photo pages through the actual API client", async () => {
    const urls: string[] = [];
    const client = createApiClient({ baseUrl: "https://api.example.invalid", fetchImpl: async (url) => {
      urls.push(url);
      return Response.json({ items: [], nextCursor: null });
    } });
    const result = await client.get(libraryPath(EVENT), { limit: 24, publicationStatus: null, after: null });
    assert.deepEqual(result, { items: [], nextCursor: null });
    await client.get(libraryPath(EVENT), { limit: 24, publicationStatus: publicationFilter("review"), after: parseUuid(PHOTO) });
    await client.get(libraryPath(EVENT), {
      limit: 24, publicationStatus: publicationFilter("deleted&limit=999"), after: parseUuid("../admin"),
    });
    assert.deepEqual(urls, [
      `https://api.example.invalid/v1/organizer/events/${EVENT}/photos?limit=24`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/photos?limit=24&publicationStatus=review&after=${PHOTO}`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/photos?limit=24`,
    ]);
  });

  it("loads initial and paginated matches through the actual API client", async () => {
    const urls: string[] = [];
    const client = createApiClient({ baseUrl: "https://api.example.invalid", fetchImpl: async (url) => {
      urls.push(url);
      return Response.json({ items: [], nextCursor: null });
    } });
    await client.get(matchesPath(EVENT), { limit: 50, cursor: null });
    await client.get(matchesPath(EVENT), { limit: 50, cursor: parseUuid(MATCH) });
    assert.deepEqual(urls, [
      `https://api.example.invalid/v1/organizer/events/${EVENT}/matches?limit=50`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/matches?limit=50&cursor=${MATCH}`,
    ]);
  });

  it("looks up corrected bibs through the actual API client without losing leading zeros", async () => {
    const urls: string[] = [];
    const client = createApiClient({ baseUrl: "https://api.example.invalid", fetchImpl: async (url) => {
      urls.push(url);
      return Response.json({ items: [] });
    } });
    for (const bib of ["0042", "A-0042"]) {
      const correction = parseCorrectionForm(form({
        detectedBibId: MATCH, correctedBibNumber: bib, correctionToken: TOKEN, reason: "smudged",
      }));
      await client.get(registrationByBibPath(EVENT), { bibNumber: correction.body.correctedBibNumber });
    }
    assert.deepEqual(urls, [
      `https://api.example.invalid/v1/organizer/events/${EVENT}/registrations?bibNumber=0042`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/registrations?bibNumber=A-0042`,
    ]);
  });

  it("still rejects malformed helper paths before fetching", async () => {
    let calls = 0;
    const client = createApiClient({ baseUrl: "https://api.example.invalid", fetchImpl: async () => {
      calls++;
      return Response.json({});
    } });
    for (const helper of [libraryPath, matchesPath, registrationByBibPath]) {
      for (const event of ["../admin", "x//y", "x?limit=999", "x#fragment", "%2e%2e"]) {
        await assert.rejects(client.get(helper(event), { limit: 24 }), /malformed API path/);
      }
      await assert.rejects(client.get(`${helper(EVENT)}?limit=24`), /malformed API path/);
    }
    assert.equal(calls, 0);
  });

  it("renders only https signed preview URLs without credentials", () => {
    assert.equal(safeImageUrl("https://bucket.s3.amazonaws.com/k?X-Amz-Signature=x"), "https://bucket.s3.amazonaws.com/k?X-Amz-Signature=x");
    for (const bad of ["javascript:alert(1)", "http://x.invalid/a", "https://u:p@x.invalid/a", "", null, 3]) {
      assert.equal(safeImageUrl(bad), null);
    }
  });

  it("validates bulk publication", () => {
    const parsed = parsePublicationForm(form({ publicationStatus: "published", photoId: [PHOTO, PHOTO.toUpperCase()] }));
    assert.deepEqual(parsed, { status: "published", photoIds: [PHOTO] });
    assert.throws(() => parsePublicationForm(form({ publicationStatus: "published" })));
    assert.throws(() => parsePublicationForm(form({ publicationStatus: "deleted", photoId: PHOTO })));
    assert.throws(() => parsePublicationForm(form({ publicationStatus: "hidden", photoId: "../x" })));
    const many = Array.from({ length: 101 }, (_, i) => `30000000-0000-4000-8000-${String(i).padStart(12, "0")}`);
    assert.throws(() => parsePublicationForm(form({ publicationStatus: "hidden", photoId: many })));
  });

  it("validates reviews with reasons and tokens", () => {
    const ok = parseReviewForm(form({ action: "approve", matchId: MATCH, expectedDecision: "candidate", reviewToken: TOKEN, reason: " bib clearly visible " }));
    assert.deepEqual(ok, { action: "approve", matchId: MATCH, body: { expectedDecision: "candidate", reviewToken: TOKEN, reason: "bib clearly visible" } });
    const base = { action: "reject", matchId: MATCH, expectedDecision: "candidate", reviewToken: TOKEN, reason: "x" };
    assert.throws(() => parseReviewForm(form({ ...base, action: "delete" })));
    assert.throws(() => parseReviewForm(form({ ...base, reviewToken: "zz" })));
    assert.equal(parseReviewForm(form({ ...base, reason: "" })).body.reason, "Rejected in match review");
    assert.equal(parseReviewForm(form({ ...base, action: "approve", reason: "   " })).body.reason, "Approved in match review");
    assert.equal(parseReviewForm(form({ ...base, action: "reset", expectedDecision: "approved", reason: "" })).body.reason, "Reset to candidate in match review");
    assert.throws(() => parseReviewForm(form({ ...base, reason: "line\nbreak" })));
    assert.throws(() => parseReviewForm(form({ ...base, reason: "x".repeat(501) })));
    assert.throws(() => parseReviewForm(form({ ...base, expectedDecision: "deleted" })));
  });

  it("validates bib corrections; leading zeros kept", () => {
    const ok = parseCorrectionForm(form({ detectedBibId: MATCH, correctedBibNumber: "0042", expectedCorrectedBibNumber: "", correctionToken: TOKEN, reason: "smudged" }));
    assert.deepEqual(ok.body, { correctedBibNumber: "0042", expectedCorrectedBibNumber: null, correctionToken: TOKEN, reason: "smudged" });
    const base = { detectedBibId: MATCH, correctedBibNumber: "42", correctionToken: TOKEN, reason: "x" };
    assert.throws(() => parseCorrectionForm(form({ ...base, correctedBibNumber: "-1" })));
    assert.throws(() => parseCorrectionForm(form({ ...base, correctedBibNumber: "4 2" })));
    assert.throws(() => parseCorrectionForm(form({ ...base, detectedBibId: "x" })));
    assert.equal(parseCorrectionForm(form({ ...base, reason: "" })).body.reason, "Bib corrected in match review");
  });

  it("shows fixed allowance messages only", () => {
    assert.equal(allowanceLabel("none"), null);
    assert.equal(allowanceLabel(null), null);
    assert.match(allowanceLabel("exceeded")!, /exceeds/);
    assert.equal(allowanceLabel("<b>"), null);
  });
});

describe("thumbnail requests", () => {
  it("asks the API for every photo except failed ones, since processingStatus stays pending", () => {
    assert.equal(shouldRequestThumbnail({ processingStatus: "pending" }), true);
    assert.equal(shouldRequestThumbnail({ processingStatus: "running" }), true);
    assert.equal(shouldRequestThumbnail({ processingStatus: "completed" }), true);
    assert.equal(shouldRequestThumbnail({ processingStatus: "failed" }), false);
  });
});

describe("review photo previews", () => {
  it("accepts only the two staff preview variants", () => {
    assert.equal(previewVariant("thumbnail"), "thumbnail");
    assert.equal(previewVariant("watermarked_preview"), "watermarked_preview");
    for (const bad of ["original", "Thumbnail", "", "../thumbnail", null, undefined, 1]) {
      assert.equal(previewVariant(bad), null);
    }
  });

  it("builds the API variant path and the same-origin review link", () => {
    assert.equal(thumbnailPath(EVENT, PHOTO), `/v1/organizer/events/${EVENT}/photos/${PHOTO}/variants/thumbnail/url`);
    assert.equal(
      variantUrlPath(EVENT, PHOTO, "watermarked_preview"),
      `/v1/organizer/events/${EVENT}/photos/${PHOTO}/variants/watermarked_preview/url`,
    );
    const ORG = "10000000-0000-4000-8000-000000000001";
    assert.equal(
      reviewPhotoHref(ORG, EVENT, PHOTO, "thumbnail"),
      `/dashboard/o/${ORG}/events/${EVENT}/review/photo/${PHOTO}/thumbnail`,
    );
  });
});

describe("busyRetrier", () => {
  const noSleep = async () => {};
  it("retries a busy 503 with the given delays and returns the later success", async () => {
    const slept: number[] = [];
    let calls = 0;
    const retry = busyRetrier(5000, [250, 600, 1200], async (ms) => { slept.push(ms); });
    const value = await retry(async () => {
      calls++;
      if (calls < 3) throw new ApiError(503, "unavailable");
      return "ok";
    });
    assert.equal(value, "ok");
    assert.equal(calls, 3);
    assert.deepEqual(slept, [250, 600]);
  });

  it("gives up after the last delay and rethrows the 503", async () => {
    let calls = 0;
    const retry = busyRetrier(5000, [1, 1], noSleep);
    await assert.rejects(
      retry(async () => { calls++; throw new ApiError(503, "unavailable"); }),
      (e: unknown) => e instanceof ApiError && e.status === 503,
    );
    assert.equal(calls, 3);
  });

  it("never retries other errors or an unreachable API", async () => {
    for (const error of [new ApiError(503, "api_unreachable"), new ApiError(403, "denied"), new ApiError(404, "missing"), new Error("boom")]) {
      let calls = 0;
      const retry = busyRetrier(5000, [1, 1], noSleep);
      await assert.rejects(retry(async () => { calls++; throw error; }));
      assert.equal(calls, 1);
    }
  });

  it("shares one waiting budget across calls", async () => {
    const slept: number[] = [];
    const retry = busyRetrier(1000, [600, 600], async (ms) => { slept.push(ms); });
    const busy = async () => { throw new ApiError(503, "unavailable"); };
    await assert.rejects(retry(busy));
    await assert.rejects(retry(busy));
    assert.deepEqual(slept, [600]);
  });
});

describe("reviewReturnPath", () => {
  const ORG = "10000000-0000-4000-8000-000000000001";
  const MATCH = "40000000-0000-4000-8000-000000000001";
  const CURSOR = "50000000-0000-4000-8000-000000000001";
  const base = `/dashboard/o/${ORG}/events/${EVENT}/review`;
  it("returns to the same page, scrolled to the reviewed match", () => {
    assert.equal(reviewReturnPath(ORG, EVENT, CURSOR, MATCH), `${base}?cursor=${CURSOR}#match-${MATCH}`);
    assert.equal(reviewReturnPath(ORG, EVENT, null, MATCH), `${base}#match-${MATCH}`);
    assert.equal(reviewReturnPath(ORG, EVENT, null, null), base);
  });
  it("ignores anything that is not a UUID", () => {
    assert.equal(reviewReturnPath(ORG, EVENT, "https://evil.example", "x#y"), base);
  });
});

describe("bib search", () => {
  const ORG = "10000000-0000-4000-8000-000000000001";
  const base = `/dashboard/o/${ORG}/events/${EVENT}/review`;
  it("keeps bibs exactly, including leading zeros", () => {
    assert.equal(parseBibSearch(" 0042 "), "0042");
    assert.equal(parseBibSearch("A-12"), "A-12");
    for (const bad of ["", " ", "-1", "4 2", "x".repeat(33), "<b>", null, 42]) assert.equal(parseBibSearch(bad), null);
  });
  it("keeps the bib search when returning from a review action", () => {
    const MATCH = "40000000-0000-4000-8000-000000000001";
    assert.equal(reviewReturnPath(ORG, EVENT, null, MATCH, "0042"), `${base}?bib=0042#match-${MATCH}`);
    assert.equal(reviewReturnPath(ORG, EVENT, null, null, "bad bib"), base);
  });
});

describe("photo deletion form", () => {
  const form = (entries: [string, string][]) => {
    const f = new FormData();
    for (const [k, v] of entries) f.append(k, v);
    return f;
  };
  it("requires the explicit confirmation", () => {
    assert.throws(() => parseDeletionForm(form([["photoId", PHOTO]])), /permanent/);
    assert.throws(() => parseDeletionForm(form([["photoId", PHOTO], ["confirmDelete", "on"]])), /permanent/);
  });
  it("accepts unique valid ids and dedupes repeats", () => {
    assert.deepEqual(parseDeletionForm(form([["confirmDelete", "yes"], ["photoId", PHOTO], ["photoId", PHOTO]])), { photoIds: [PHOTO] });
  });
  it("rejects missing, malformed and too many ids", () => {
    assert.throws(() => parseDeletionForm(form([["confirmDelete", "yes"]])), /select at least one/);
    assert.throws(() => parseDeletionForm(form([["confirmDelete", "yes"], ["photoId", "x"]])), /invalid/);
    const many: [string, string][] = [["confirmDelete", "yes"]];
    for (let i = 0; i < 101; i++) many.push(["photoId", `30000000-0000-4000-8000-${String(i).padStart(12, "0")}`]);
    assert.throws(() => parseDeletionForm(form(many)), /too many/);
  });
  it("targets the bulk deletion route", () => {
    assert.equal(photoDeletionPath(EVENT), `/v1/organizer/events/${EVENT}/photos/deletions`);
  });
});

describe("delete all photos", () => {
  it("requires the typed phrase", () => {
    const f = new FormData();
    assert.throws(() => parseDeleteAllForm(f), /DELETE ALL/);
    f.set("confirmDeleteAll", "delete all");
    assert.throws(() => parseDeleteAllForm(f), /DELETE ALL/);
    f.set("confirmDeleteAll", " DELETE ALL ");
    parseDeleteAllForm(f);
  });

  function fakeEvent(count: number, failFirstDelete = false) {
    const ids = Array.from({ length: count }, (_, i) => `30000000-0000-4000-8000-${String(i).padStart(12, "0")}`);
    const posts: string[][] = [];
    let failed = !failFirstDelete;
    const client = {
      async get<T>(_path: string, query?: Record<string, unknown>) {
        const limit = Number(query?.limit ?? 50);
        return { items: ids.slice(0, limit).map((id) => ({ id })), nextCursor: null } as T;
      },
      async send<T>(_method: string, path: string, opts?: { body?: unknown }) {
        assert.equal(path, `/v1/organizer/events/${EVENT}/photos/deletions`);
        if (!failed) { failed = true; throw new ApiError(503, "unavailable"); }
        const batch = (opts!.body as { photoIds: string[] }).photoIds;
        posts.push(batch);
        for (const id of batch) ids.splice(ids.indexOf(id), 1);
        return undefined as T;
      },
    };
    return { client, posts, ids };
  }

  it("deletes everything in batches of at most 100", async () => {
    const { client, posts, ids } = fakeEvent(250);
    const result = await deleteAllPhotos(client as never, EVENT);
    assert.deepEqual(result, { deleted: 250, remaining: false });
    assert.deepEqual(posts.map((b) => b.length), [100, 100, 50]);
    assert.equal(ids.length, 0);
  });

  it("stops at the round limit and reports what remains", async () => {
    const { client } = fakeEvent(350);
    assert.deepEqual(await deleteAllPhotos(client as never, EVENT, { maxRounds: 2 }), { deleted: 200, remaining: true });
  });

  it("stops before the next call once the time budget is spent", async () => {
    const { client, posts } = fakeEvent(500);
    let t = 0;
    const result = await deleteAllPhotos(client as never, EVENT, { budgetMs: 1000, now: () => (t += 400) });
    assert.equal(result.remaining, true);
    assert.ok(posts.length <= 1);
  });

  it("does not retry or swallow a non-busy error", async () => {
    const client = {
      async get<T>() { return { items: [{ id: PHOTO }], nextCursor: null } as T; },
      async send<T>(): Promise<T> { throw new ApiError(404, "not_found"); },
    };
    await assert.rejects(deleteAllPhotos(client as never, EVENT), (e: unknown) => e instanceof ApiError && e.status === 404);
  });

  it("retries a busy 503 on a deletion request", async () => {
    const { client, posts } = fakeEvent(5, true);
    assert.deepEqual(await deleteAllPhotos(client as never, EVENT), { deleted: 5, remaining: false });
    assert.equal(posts.length, 1);
  });
});
