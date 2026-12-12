import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { canHide, galleryShop } from "../src/lib/gallery-shop.ts";
import { createOrdersClient, OrderApiError, readOrderFlash, type FetchLike } from "../src/lib/orders.ts";
import { cleanPage } from "../src/lib/participant-gallery.ts";

// P4-010: "This isn't me" on photos the runner's face found.
const PHOTO = "40000000-0000-4000-8000-000000000001";
const OTHER = "40000000-0000-4000-8000-000000000002";

function client(response: () => Response) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return response();
  };
  const orders = createOrdersClient({ baseUrl: "http://api.internal/", token: "v1.local.synthetic", origin: "https://web.example.invalid", fetchImpl });
  return { calls, orders };
}

describe("This isn't me", () => {
  it("posts to the not-me route with the origin and accepts an empty 204", async () => {
    const { calls, orders } = client(() => new Response(null, { status: 204 }));
    await orders.notMe(PHOTO);
    assert.equal(calls.length, 1);
    assert.equal(calls[0]!.url, `http://api.internal/v1/participant/photos/${PHOTO}/not-me`);
    assert.equal(calls[0]!.init.method, "POST");
    assert.equal((calls[0]!.init.headers as Record<string, string>).Origin, "https://web.example.invalid");
  });

  it("refuses a malformed photo id without calling the API and passes refusal reasons on", async () => {
    const none = client(() => new Response(null, { status: 204 }));
    await assert.rejects(none.orders.notMe("../orders"), (e) => e instanceof OrderApiError && e.status === 404);
    assert.equal(none.calls.length, 0);
    const owned = client(() => new Response(JSON.stringify({ reason: "already_owned" }), { status: 409 }));
    await assert.rejects(owned.orders.notMe(PHOTO), (e) => e instanceof OrderApiError && e.reason === "already_owned");
  });

  it("keeps foundByFace only when the API says exactly true", () => {
    const item = (foundByFace: unknown) => ({
      photoId: PHOTO,
      previewUrl: "https://cdn.example.invalid/p",
      previewExpiresAt: "2026-12-12T00:00:00Z",
      thumbnailUrl: "https://cdn.example.invalid/t",
      thumbnailExpiresAt: "2026-12-12T00:00:00Z",
      foundByFace,
    });
    const page = cleanPage({ items: [item(true), item("true"), item(undefined)], totalCount: 3 });
    assert.deepEqual(page.items.map((p) => p.foundByFace), [true, false, false]);
  });

  it("shows the button only on face-found photos not bought alone or being paid for", () => {
    const shop = { ...galleryShop(undefined, null, 2), owned: [OTHER], paying: [] as string[] };
    const photo = (photoId: string, foundByFace: boolean) => ({ photoId, previewUrl: "", thumbnailUrl: "", foundByFace });
    assert.equal(canHide(shop, photo(PHOTO, true)), true);
    assert.equal(canHide(shop, photo(PHOTO, false)), false);
    assert.equal(canHide(shop, photo(OTHER, true)), false);
    assert.equal(canHide({ ...shop, paying: [PHOTO] }, photo(PHOTO, true)), false);
  });

  it("explains each result with fixed text", () => {
    assert.match(readOrderFlash({ n: "photo_hidden" }).notice ?? "", /removed from your gallery/);
    assert.match(readOrderFlash({ e: "hide_owned" }).error ?? "", /You bought this photo/);
    assert.match(readOrderFlash({ e: "hide_paying" }).error ?? "", /payment you started/);
    assert.match(readOrderFlash({ e: "hide_gone" }).error ?? "", /cannot be removed/);
  });
});
