import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { FetchLike } from "../src/lib/api-client.ts";
import type { ParticipantApi } from "../src/lib/participant-auth.ts";
import { cleanPage, galleryCursor, galleryLinks, loadAllGalleryPhotos, loadGallery } from "../src/lib/participant-gallery.ts";

const SESSION = "v1.local.eyJhIjoiYiJ9.c2VjcmV0c2VjcmV0.c2lnbmF0dXJl";
const PHOTO = "15000000-0000-4000-8000-000000000001";
const item = {
  photoId: PHOTO,
  previewUrl: "https://synthetic-previews.s3.amazonaws.com/previews/a.jpg?X-Amz-Signature=x",
  previewExpiresAt: "2026-12-07T10:02:00Z",
  capturedAt: null,
  thumbnailUrl: "https://synthetic-previews.s3.amazonaws.com/thumbnails/a.jpg?X-Amz-Signature=y",
  thumbnailExpiresAt: "2026-12-07T10:02:00Z",
};

function api(responder: (url: string) => Response) {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return responder(url);
  };
  const config: ParticipantApi = { baseUrl: "http://api.internal/", webOrigin: "https://web.invalid", fetchImpl };
  return { calls, config };
}

describe("participant gallery", () => {
  it("sends only the session cookie and a validated cursor", async () => {
    const { calls, config } = api(() => new Response(JSON.stringify({ items: [item], nextCursor: "abc_-1", totalCount: 30 }), { status: 200 }));
    const page = await loadGallery(config, SESSION, "Zm9v");
    assert.deepEqual(page, { items: [item], nextCursor: "abc_-1", totalCount: 30 });
    const call = calls[0]!;
    assert.equal(call.url, "http://api.internal/v1/participant/photos?cursor=Zm9v");
    assert.equal(new Headers(call.init.headers).get("cookie"), `participant_session=${SESSION}`);
    assert.equal(call.init.method, "GET");
    assert.equal(call.init.redirect, "error");
    assert.equal(call.init.cache, "no-store");
    // No bib, registration or event from the browser is ever added.
    assert.ok(!/bib|registration|event/i.test(call.url));
  });

  it("treats 401 and a missing session as signed out, and restarts on a bad cursor", async () => {
    const gone = api(() => new Response(null, { status: 401 }));
    assert.equal(await loadGallery(gone.config, SESSION), null);
    assert.equal(await loadGallery(gone.config, undefined), null);
    assert.equal(await loadGallery(gone.config, "x; admin=1"), null);
    assert.equal(gone.calls.length, 1);
    let first = true;
    const stale = api(() => {
      if (first) { first = false; return new Response("{}", { status: 422 }); }
      return new Response(JSON.stringify({ items: [], nextCursor: null, totalCount: 0 }), { status: 200 });
    });
    assert.deepEqual(await loadGallery(stale.config, SESSION, "old"), { items: [], nextCursor: null, totalCount: 0 });
    assert.equal(stale.calls[1]!.url, "http://api.internal/v1/participant/photos");
    const down = api(() => new Response("{}", { status: 503 }));
    await assert.rejects(loadGallery(down.config, SESSION), /status 503/);
  });

  it("drops malformed items and non-https links", () => {
    const page = cleanPage({
      items: [
        item,
        { ...item, photoId: "not-a-uuid" },
        { ...item, previewUrl: "javascript:alert(1)" },
        { ...item, thumbnailUrl: "http://plain.invalid/x.jpg" },
        { ...item, originalObjectKey: "originals/x" },
        null,
      ],
      nextCursor: "bad cursor!",
      totalCount: -3,
    });
    assert.equal(page.items.length, 2);
    assert.ok(page.items.every(photo => !("originalObjectKey" in photo)));
    assert.equal(page.nextCursor, null);
    assert.equal(page.totalCount, 2);
  });

  it("accepts only opaque cursors from the query string", () => {
    assert.equal(galleryCursor("eyJhIjoxfQ"), "eyJhIjoxfQ");
    for (const value of [undefined, "", "a b", "../x", "a".repeat(201), 5, ["x"]]) {
      assert.equal(galleryCursor(value), undefined);
    }
  });
});

describe("all gallery photos (P5-008 downloads)", () => {
  const photo = (n: number) => ({ ...item, photoId: `15000000-0000-4000-8000-${String(n).padStart(12, "0")}` });
  const page = (items: unknown[], nextCursor: string | null) =>
    new Response(JSON.stringify({ items, nextCursor, totalCount: 3 }), { status: 200 });

  it("follows cursors until the last page", async () => {
    const { calls, config } = api((url) =>
      url.includes("cursor=") ? page([photo(3)], null) : page([photo(1), photo(2)], "next1"),
    );
    const photos = await loadAllGalleryPhotos(config, SESSION);
    assert.deepEqual(photos?.map((p) => p.photoId.slice(-1)), ["1", "2", "3"]);
    assert.equal(calls.length, 2);
  });

  it("stops at the page cap and returns null only when signed out from the start", async () => {
    const endless = api(() => page([photo(1)], "again"));
    assert.equal((await loadAllGalleryPhotos(endless.config, SESSION, 3))?.length, 3);
    assert.equal(endless.calls.length, 3);
    const gone = api(() => new Response("", { status: 401 }));
    assert.equal(await loadAllGalleryPhotos(gone.config, SESSION), null);
    let first = true;
    const later = api(() => {
      if (first) {
        first = false;
        return page([photo(1)], "next1");
      }
      return new Response("", { status: 401 });
    });
    assert.equal((await loadAllGalleryPhotos(later.config, SESSION))?.length, 1);
  });
});

describe("gallery links", () => {
  const EVENT = "20000000-0000-4000-8000-000000000001";

  it("always links the runner to their orders", () => {
    assert.deepEqual(galleryLinks(EVENT, false), [{ href: "/participant/orders", label: "Your orders" }]);
  });

  it("adds the selfie page only when face search is available", () => {
    assert.deepEqual(galleryLinks(EVENT, true).map((l) => l.href), ["/participant/orders", `/events/${EVENT}/me/face`]);
    for (const value of [undefined, null, "true", 1, {}]) {
      assert.equal(galleryLinks(EVENT, value).length, 1);
    }
  });

  it("builds no links from a malformed event id", () => {
    assert.deepEqual(galleryLinks("../admin", true), []);
  });
});
