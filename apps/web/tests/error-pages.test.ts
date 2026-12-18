import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-041: the root 404 page (round 36, ErrorNotFound-jw9o) and the public event page's error
// boundary (36b, ErrorEvent-pn0w), both in the public header and footer.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const FILES = { notFound: "src/app/not-found.tsx", eventError: "src/app/events/[eventId]/error.tsx" } as const;

/** Renders both pages to HTML in a child process, with next/link and CSS imports stubbed. */
function render(): Record<keyof typeof FILES, string> {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createRequire, registerHooks } from "node:module";
    import { pathToFileURL as fileUrl } from "node:url";
    const reactUrl = fileUrl(createRequire(fileUrl(process.cwd() + "/").href).resolve("react")).href;
    registerHooks({
      resolve(specifier, context, next) {
        if (specifier === "next/link") return { url: "stub:link", shortCircuit: true };
        if (specifier.endsWith(".css")) return { url: "stub:css", shortCircuit: true };
        return next(specifier, context);
      },
      load(url, context, next) {
        if (url === "stub:css") return { format: "module", source: "export default {};", shortCircuit: true };
        if (url === "stub:link") return { format: "module", shortCircuit: true, source: 'import { createElement } from "' + reactUrl + '"; export default function Link({ prefetch, ...props }) { return createElement("a", props); }' };
        return next(url, context);
      },
    });
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { pathToFileURL } = await import("node:url");
    const out = {};
    for (const [name, file] of Object.entries(${JSON.stringify(FILES)})) {
      const page = await import(pathToFileURL(file).href);
      out[name] = renderToStaticMarkup(createElement(page.default, { error: new Error("secret detail"), reset: () => {} }));
    }
    process.stdout.write(JSON.stringify(out));
  `], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout) as Record<keyof typeof FILES, string>;
}

const html = render();
const hrefs = (markup: string) => [...markup.matchAll(/href="([^"]*)"/g)].map((match) => match[1]);

describe("root 404 page", () => {
  const source = read(FILES.notFound);

  it("is a plain synchronous page with no data reads, props or session", () => {
    // Next.js serves the root not-found.tsx with status 404 for unknown addresses and notFound().
    assert.ok(existsSync(new URL(`../${FILES.notFound}`, import.meta.url)));
    assert.match(source, /export default function NotFound\(\) \{/);
    assert.doesNotMatch(source, /async|await|fetch\(|server\/|lib\/api|cookies|headers\(|requireViewer|params|"use client"/);
    // Only the 404 page itself: no other boundary is added above the dashboard.
    assert.ok(!existsSync(new URL("../src/app/error.tsx", import.meta.url)));
  });

  it("shows the same fixed page with static links in the public chrome", () => {
    const markup = html.notFound;
    assert.match(markup, /<header class="hm-nav">/);
    assert.match(markup, /<footer/);
    assert.match(markup, /<h1 id="not-found-title" class="hm-err__h">Page not found<\/h1>/);
    assert.match(markup, /The address may be wrong, or the event is not public yet\./);
    assert.match(markup, /<a class="hm-btn hm-btn--primary" href="\/#events">Find your event<\/a>/);
    assert.equal(markup.match(/hm-btn--primary/g)?.length, 1);
    for (const href of hrefs(markup)) assert.match(href ?? "", /^(\/|#main-content|mailto:|https:\/\/)/, href);
    assert.doesNotMatch(markup, /href="\/dashboard|sidebar|>New</);
  });

  it("draws no staff chrome, so it renders the same under /dashboard", () => {
    // The root boundary renders inside the root layout only; the page takes no route input.
    assert.doesNotMatch(source, /Sidebar|StaffTopbar|app-main/);
    assert.equal(html.notFound, render().notFound);
  });
});

describe("public event page error", () => {
  const source = read(FILES.eventError);

  it("is a client boundary with fixed wording, Try again and static links", () => {
    assert.match(source, /^"use client";/);
    assert.match(source, /onClick=\{\(\) => reset\(\)\}>Try again<\/button>/);
    assert.doesNotMatch(source, /error\.(message|stack|digest)|fetch\(|server\//);
    const markup = html.eventError;
    assert.doesNotMatch(markup, /secret detail/);
    assert.match(markup, /<header class="hm-nav">/);
    assert.match(markup, /<h1 id="event-error-title" class="hm-err__h">Your photos could not be loaded<\/h1>/);
    assert.match(markup, /The gallery is not available right now\. Try again in a moment\./);
    assert.match(markup, /href="\/contact">Contact support</);
    assert.match(markup, /Nothing you bought is lost\. Your orders and downloads are kept\./);
    assert.equal(markup.match(/hm-btn--primary/g)?.length, 1);
  });

  it("leaves the event page's notFound() and the gallery's own boundary in place", () => {
    assert.match(read("src/app/events/[eventId]/page.tsx"), /notFound\(\)/);
    const gallery = read("src/app/events/[eventId]/me/error.tsx");
    assert.match(gallery, /export default function GalleryError/);
    assert.doesNotMatch(gallery, /error\.(message|stack|digest)/);
  });
});
