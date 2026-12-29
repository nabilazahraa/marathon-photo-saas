import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { CC_PHOTOS } from "../src/lib/photo-credits.ts";

// P6-052: the photo credits left the footers for one page, linked from About. The Creative Commons
// licences require them, so every photo the site shows must be credited or need no credit.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const sources = readdirSync(join(WEB, "src"), { recursive: true, encoding: "utf8" })
  .map((path) => `src/${path.replaceAll("\\", "/")}`)
  .filter((path) => /\.(tsx?|css)$/.test(path) && path !== "src/lib/photo-credits.ts");
/** Unsplash (hero/, about/) and Pexels (showcase/) photos: their licences need no credit. The founders' own portraits (team/, P6-053) need none either. */
const NO_CREDIT = /^\/img\/(home\/(hero|showcase)|about|team)\//;

describe("photo credits (P6-052)", () => {
  it("credits every photo the site shows that needs it", () => {
    const shown = new Set(sources.flatMap((path) => [...read(path).matchAll(/\/img\/[a-z0-9/_-]+\.(?:jpe?g|png|webp|avif)/g)].map((m) => m[0])));
    const needed = [...shown].filter((file) => !NO_CREDIT.test(file)).sort();
    assert.deepEqual(needed, CC_PHOTOS.flatMap((photo) => photo.files).sort());
    for (const photo of CC_PHOTOS) for (const file of [photo.thumb, ...photo.files]) assert.ok(existsSync(join(WEB, "public", file)), file);
  });

  it("names the right author, source and licence for each file", () => {
    const facts = Object.fromEntries(CC_PHOTOS.flatMap((p) => p.files.map((file) => [file, `${p.author} | ${p.licence.name} | ${p.licence.url}`])));
    const milosevic = "Petar Milošević | CC BY-SA 4.0 | https://creativecommons.org/licenses/by-sa/4.0/";
    const gadl = "gadl | CC BY-SA 2.0 | https://creativecommons.org/licenses/by-sa/2.0/";
    const smith = "Richard Smith | CC BY 2.0 | https://creativecommons.org/licenses/by/2.0/";
    assert.deepEqual(facts, {
      "/img/home/hero-stride.jpg": milosevic,
      "/img/home/pick-3.jpg": milosevic,
      "/img/home/pick-1.jpg": gadl,
      "/img/public/riverside.jpg": gadl,
      "/img/home/pick-2.jpg": "DanHuddleston | CC BY-SA 4.0 | https://creativecommons.org/licenses/by-sa/4.0/",
      "/img/auth/start-line.jpg": smith,
      "/img/auth/start-line-800.jpg": smith,
      "/img/home/bib-read.jpg": "Marie-Lan Nguyen | CC BY 3.0 | https://creativecommons.org/licenses/by/3.0/",
    });
    assert.deepEqual(CC_PHOTOS.map((p) => p.source.replace("https://commons.wikimedia.org/wiki/File:", "")), [
      "Human_running_gait_-_terminal_swing_to_heel_strike_(runner_with_Asics_Metaspeed_Edge_Paris_-_2024_Ljubljana_Marathon).jpg",
      "Runners_along_the_Seine_in_the_2007_Paris_Marathon.jpg",
      "2021_London_Marathon.jpg",
      "Chicago_2005_marathon_start.jpg",
      "David_Bizet_-_Marathon_de_Paris_2014.jpg",
    ]);
  });

  it("lists every page that shows each photo, and how it was changed", () => {
    // The homepage's hero photos are listed in lib/hero-slides.ts.
    const route = (path: string) => (path === "src/lib/hero-slides.ts" ? "/" : path.replace(/^src\/app/, "").replace(/\/?page\.tsx$/, "") || "/");
    for (const photo of CC_PHOTOS) {
      const shownOn = new Set(sources.filter((path) => photo.files.some((file) => read(path).includes(file))).map(route));
      assert.deepEqual(photo.pages.map((page) => page.href).sort(), [...shownOn].sort(), photo.title);
    }
    assert.deepEqual(CC_PHOTOS.map((photo) => photo.changes), ["Cropped, and tinted at the top of the homepage.", "Cropped.", "Cropped.", "Cropped and tinted.", "Cropped."]);
  });

  it("shows the author, source, licence and changes, and no footer carries a credit", () => {
    const page = read("src/app/photo-credits/page.tsx");
    for (const field of ["href={photo.source}", "{photo.title}", "{photo.author}", "href={photo.licence.url}", "{photo.licence.name}", "{photo.changes}"]) assert.ok(page.includes(field), field);
    assert.match(read("src/app/about/page.tsx"), /href="\/photo-credits">Photo credits</);
    for (const path of sources) assert.doesNotMatch(read(path), /creativecommons\.org|Footer credits=/, path);
  });
});
