import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import {
  carryOnLabel,
  describeListFailure,
  describeRefusal,
  describeRun,
  gapBefore,
  oneAtATime,
  runDownloads,
  unfinished,
  withLateFailures,
  type LinkResult,
} from "../src/lib/download-all.ts";
import { dropWaiting, savePhoto } from "../src/lib/save-photo.ts";

const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const ids = (count: number) => Array.from({ length: count }, (_, index) => `p${index + 1}`);

/** Runs with a made-up answer per photo and no real waiting. */
async function run(photoIds: string[], answer: (id: string) => LinkResult | Error, stopAfter = Infinity) {
  const asked: string[] = [];
  const saved: string[] = [];
  const waits: number[] = [];
  const places: number[] = [];
  const result = await runDownloads({
    photoIds,
    link: async (id) => {
      asked.push(id);
      const got = answer(id);
      if (got instanceof Error) throw got;
      return got;
    },
    save: (id, url) => saved.push(`${id}=${url}`),
    wait: async (ms) => void waits.push(ms),
    stopped: () => saved.length >= stopAfter,
    progress: (place) => places.push(place),
  });
  return { result, asked, saved, waits, places };
}
const fine = (id: string): LinkResult => ({ ok: true, url: `https://photos.invalid/${id}` });
const HELD = "If only the first one arrives, your browser held the others back: allow multiple downloads for this site, then press “Download all again”.";
const OPEN = "Keep this page open until they are there.";
const ENDED = "Your sign-in has ended. Reload the page to sign in again. If you can’t, the organizer has closed the gallery.";
const no = (why: "ended" | "closed" | "gone" | "failed"): LinkResult => ({ ok: false, why });

describe("P6-068 download all: the run", () => {
  it("asks for each link just before saving that photo, in order", async () => {
    const { result, asked, saved, waits, places } = await run(ids(8), fine);
    assert.deepEqual(asked, ids(8));
    assert.deepEqual(saved, ids(8).map((id) => `${id}=https://photos.invalid/${id}`));
    assert.deepEqual(waits, [1000, 1000, 1000, 1000, 1000, 3000, 3000]);
    assert.deepEqual(places, [1, 2, 3, 4, 5, 6, 7, 8]);
    assert.deepEqual(result, { started: ids(8), failed: [], gone: [], left: [], early: null });
    assert.equal(gapBefore(0), 0);
    // Six at a time reach a slow line, so it never says that all of them started or were saved.
    assert.deepEqual(describeRun(result), { text: `All 8 photos are on their way to your downloads folder. ${OPEN} ${HELD}`, error: false });
    assert.equal(carryOnLabel(result), null);
  });

  it("carries on past one failure and retries only that photo", async () => {
    const { result, saved } = await run(ids(4), (id) => (id === "p2" ? new Error("offline") : fine(id)));
    assert.equal(saved.length, 3);
    assert.deepEqual(unfinished(result), ["p2"]);
    assert.deepEqual(describeRun(result), { text: `3 of 4 photos are on their way to your downloads folder. ${OPEN} 1 photo didn’t download. ${HELD}`, error: true });
    assert.equal(carryOnLabel(result), "Try again (1)");
    const again = await run(unfinished(result), fine);
    assert.deepEqual(again.asked, ["p2"]);
    assert.deepEqual(describeRun(again.result), { text: "Your photo is on its way to your downloads folder. Keep this page open until it is there.", error: false });
  });

  it("says a refused photo is no longer available and does not offer it again", async () => {
    const { result } = await run(ids(3), (id) => (id === "p1" ? no("gone") : fine(id)));
    assert.deepEqual(unfinished(result), []);
    assert.equal(carryOnLabel(result), null);
    assert.equal(describeRun(result).text, `2 of 3 photos are on their way to your downloads folder. ${OPEN} 1 photo is no longer available to you. ${HELD}`);
  });

  it("stops when the sign-in ends or the gallery closes, and says so", async () => {
    const ended = await run(ids(5), (id) => (id === "p3" ? no("ended") : fine(id)));
    assert.deepEqual(ended.asked, ["p1", "p2", "p3"]);
    assert.deepEqual(ended.result.left, ["p3", "p4", "p5"]);
    // The API answers the same when the organizer has closed the gallery, so the words cover both.
    assert.equal(describeRun(ended.result).text, `2 of 5 photos are on their way to your downloads folder. ${OPEN} ${ENDED}`);
    assert.equal(carryOnLabel(ended.result), null);
    const closed = await run(ids(5), (id) => (id === "p2" ? no("closed") : fine(id)));
    assert.equal(describeRun(closed.result).text, "1 of 5 photos is on its way to your downloads folder. Keep this page open until it is there. This gallery has closed, so no more photos can be downloaded.");
    assert.equal(carryOnLabel(closed.result), null);
  });

  it("gives up after three unanswered links in a row and keeps every photo for the next try", async () => {
    const { result, asked } = await run(ids(9), (id) => (id === "p1" ? fine(id) : no("failed")));
    assert.deepEqual(asked, ["p1", "p2", "p3", "p4"]);
    assert.deepEqual(unfinished(result), ["p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9"]);
    assert.equal(describeRun(result).text, "1 of 9 photos is on its way to your downloads folder. Keep this page open until it is there. fotosho didn’t answer. Check your internet connection, then try again. If that doesn’t help, reload the page.");
    assert.equal(carryOnLabel(result), "Download the rest (8)");
    const nothing = await run(ids(3), () => no("failed"));
    assert.deepEqual(describeRun(nothing.result), { text: "No photos were downloaded.", error: true });
  });

  it("stops when asked and can carry on from there", async () => {
    const { result, saved } = await run(ids(5), fine, 2);
    assert.equal(saved.length, 2);
    assert.deepEqual(unfinished(result), ["p3", "p4", "p5"]);
    assert.deepEqual(describeRun(result), { text: `Stopped. 2 of 5 photos are on their way to your downloads folder. ${OPEN} ${HELD}`, error: false });
  });

  it("counts a download that turned into an error page as failed, once", async () => {
    const { result } = await run(ids(3), fine);
    const late = withLateFailures(result, ["p3", "p3"]);
    assert.deepEqual(late.started, ["p1", "p2"]);
    assert.deepEqual(unfinished(late), ["p3"]);
    assert.equal(withLateFailures(result, []), result);
  });

  it("offers a photo of an earlier run whose link ran out during a retry, without miscounting", async () => {
    const { result } = await run(["p9"], fine);
    const late = withLateFailures(result, ["p4"]);
    assert.deepEqual(late.started, ["p9"]);
    assert.equal(describeRun(late).text, "1 of 2 photos is on its way to your downloads folder. Keep this page open until it is there. 1 photo didn’t download.");
    assert.equal(carryOnLabel(late), "Try again (1)");
    assert.deepEqual(unfinished(late), ["p4"]);
  });

  it("leaves iPhone and iPad with one button per photo", () => {
    const phone = (userAgent: string, maxTouchPoints = 5) => oneAtATime({ userAgent, maxTouchPoints });
    assert.equal(phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Version/18.6 Mobile/15E148 Safari/604.1"), true);
    assert.equal(phone("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 CriOS/143.0 Mobile/15E148 Safari/604.1"), true);
    assert.equal(phone("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.6 Safari/605.1.15"), true);
    assert.equal(phone("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.6 Safari/605.1.15", 0), false);
    assert.equal(phone("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36"), false);
    assert.equal(phone("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36", 10), false);
  });

  it("has fixed words for a list or a single photo that could not be read", () => {
    // A page that was open during an update of the site only works again after a reload.
    assert.match(describeListFailure("failed"), /Nothing was downloaded\. Try again\. If that doesn’t help, reload the page\.$/);
    assert.equal(describeListFailure("ended"), ENDED);
    assert.match(describeListFailure("closed"), /has closed/);
    assert.match(describeListFailure("other_event"), /different event\. To download these photos, reload the page and sign in again\.$/);
    assert.deepEqual((["ended", "closed", "gone", "failed"] as const).map(describeRefusal), [
      ENDED,
      describeListFailure("closed"),
      "This photo is no longer available to you.",
      "This photo didn’t download. Try again. If that doesn’t help, reload the page.",
    ]);
  });
});

describe("P6-068 handing a link to the browser", () => {
  const URL_1 = "https://photos.invalid/1";
  /** Just enough of a browser: the frames on the page, and where the page itself was sent. */
  function browser(userAgent: string, act: (page: { frames: Record<string, unknown>[]; sent: string[] }) => void) {
    const frames: Record<string, unknown>[] = [];
    const sent: string[] = [];
    const fakes = {
      navigator: { userAgent, maxTouchPoints: 0 },
      window: { location: { assign: (url: string) => sent.push(url) } },
      document: {
        createElement: () => {
          const frame: Record<string, unknown> = { remove: () => frames.splice(frames.indexOf(frame), 1), addEventListener: (_: string, run: () => void) => (frame.load = run) };
          return frame;
        },
        body: { append: (frame: Record<string, unknown>) => frames.push(frame) },
      },
    };
    const before = Object.keys(fakes).map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)] as const);
    for (const [name, value] of Object.entries(fakes)) Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
    try {
      act({ frames, sent });
    } finally {
      for (const [name, old] of before) old ? Object.defineProperty(globalThis, name, old) : delete (globalThis as Record<string, unknown>)[name];
    }
  }

  it("gives each photo its own hidden frame, and drops them only when asked", () => {
    browser("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/143.0.0.0", ({ frames, sent }) => {
      savePhoto(URL_1, () => {});
      savePhoto("https://photos.invalid/2", () => {});
      assert.deepEqual(frames.map(({ hidden, src, referrerPolicy }) => ({ hidden, src, referrerPolicy })), [
        { hidden: true, src: URL_1, referrerPolicy: "no-referrer" },
        { hidden: true, src: "https://photos.invalid/2", referrerPolicy: "no-referrer" },
      ]);
      // The page is not sent anywhere: a second photo would then drop the first.
      assert.deepEqual(sent, []);
      dropWaiting();
      assert.deepEqual(frames, []);
      dropWaiting();
    });
  });

  it("tells a storage error, which shows as another site's page, from a download", () => {
    browser("Mozilla/5.0 (X11; Linux x86_64) Firefox/145.0", ({ frames }) => {
      const failed: string[] = [];
      savePhoto(URL_1, () => failed.push("1"));
      const frame = frames[0] as { contentDocument: unknown; load: () => void };
      frame.contentDocument = {}; // the empty page a frame starts with
      frame.load();
      assert.deepEqual(failed, []);
      frame.contentDocument = null;
      frame.load();
      assert.deepEqual(failed, ["1"]);
      dropWaiting();
    });
  });

  it("opens the link in the page itself on an iPhone", () => {
    browser("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) Version/18.6 Mobile/15E148 Safari/604.1", ({ frames, sent }) => {
      savePhoto(URL_1, () => {});
      assert.deepEqual([frames, sent], [[], [URL_1]]);
    });
  });
});

function renderOrders(photoCount: number, galleryOpen = true): string {
  const photoIds = Array.from({ length: photoCount }, (_, index) => `40000000-0000-4000-8000-00000000000${index + 1}`);
  const props = {
    list: { galleryMode: "paid", paymentsReady: true, ownsAllEventPhotos: false, prices: [], orders: [] },
    newOrderId: "50000000-0000-4000-8000-000000000001",
    buyPackage: "/buy",
    startCheckout: "/checkout",
    entitlements: { galleryOpen, entitlements: photoIds.map((photoId) => ({ id: photoId, accessKind: "photo", photoId, grantReason: "purchase", validUntil: null })) },
    downloads: galleryOpen ? photoIds.map((photoId) => ({ photoId, thumbnailUrl: null })) : [],
  };
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { OrdersView } from "./src/app/participant/orders/OrdersView.tsx";
    const no = async () => ({ ok: false, why: "failed" });
    process.stdout.write(renderToStaticMarkup(createElement(OrdersView, { ...JSON.parse(process.argv[1]), download: { list: no, link: no } })));
  `, JSON.stringify(props)], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("P6-068 download all: the pages", () => {
  it("shows from two photos, disabled until the script runs, beside the single buttons", () => {
    const two = renderOrders(2);
    assert.match(two, /<button type="button" class="hm-btn hm-btn--secondary" disabled="">Download all<\/button>/);
    assert.equal((two.match(/aria-label="Download photo \d of 2"/g) ?? []).length, 2);
    assert.match(two, /<div role="status"><\/div>/);
    assert.doesNotMatch(renderOrders(1), /Download all/);
    assert.doesNotMatch(renderOrders(2, false), /Download all/);
  });

  it("takes the list from the session and refuses a short one", () => {
    const actions = read("src/app/participant/orders/actions.ts");
    const list = actions.slice(actions.indexOf("export async function listDownloads"), actions.indexOf("export async function downloadLink"));
    assert.match(list, /sameEvent\(event, current\)/);
    assert.match(list, /gallery\.complete && photoIds\.length > 0/);
    const link = actions.slice(actions.indexOf("export async function downloadLink"), actions.indexOf("export async function hidePhoto"));
    // After a server action that redirects to another site, Next sends every later action there.
    assert.doesNotMatch(actions, /downloadPhoto|redirect\((await )?safeDownloadUrl/);
    assert.doesNotMatch(link, /redirect\(/);
    assert.match(link, /parseUuidValue\(photoId\)/);
    assert.match(link, /safeDownloadUrl\(await orders\.download\(id\)\)/);
    const view = read("src/components/DownloadAll.tsx");
    assert.doesNotMatch(view, /console\.|localStorage|sessionStorage/);
    assert.match(view, /if \(busy\.current\) return;\n\s*busy\.current = true;/);
  });

  it("moves between the two pages without loading them anew, which would drop photos that still wait", () => {
    // Only the links to a payment leave the page; the runner is going to the payment page then.
    const orders = read("src/app/participant/orders/OrdersView.tsx");
    assert.equal((orders.match(/<Link [^>]*href=\{galleryHref\}/g) ?? []).length, 2);
    assert.deepEqual(orders.match(/<a [^>]*>/g), ['<a className="hm-link hm-co-tap" href={`/participant/orders/${order.id}/pay`}>']);
    const page = read("src/app/events/[eventId]/page.tsx");
    assert.match(page, /<Link [^>]*href="\/participant\/orders"/);
    assert.doesNotMatch(page, /<a /);
  });

  it("counts the gallery's owned photos over every page", () => {
    const page = read("src/app/events/[eventId]/page.tsx");
    assert.match(page, /const ownedCount = shop\.ownsAll \? page\.totalCount : shop\.owned\.length;/);
    assert.match(page, /\{page\.totalCount > 0 && shop\.downloadsOpen && ownedCount >= DOWNLOAD_ALL_MIN \? \(/);
    // Outside the view that starts afresh on every gallery page, so turning pages does not end a run.
    assert.ok(page.indexOf("<DownloadAll") < page.indexOf("<GalleryShopView"));
    assert.doesNotMatch(read("src/app/events/[eventId]/me/GalleryShopView.tsx"), /DownloadAll/);
  });
});
