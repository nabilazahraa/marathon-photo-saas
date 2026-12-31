import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-018: the public event page from the approved round 14, 14b and 14c boards. A visual
// rebuild: how the runner signs in, the gallery, buying and the selfie search stay as they were.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8").replace(/\r\n/g, "\n");
const page = read("src/app/events/[eventId]/page.tsx");
const header = read("src/components/EventHeader.tsx");
const css = read("src/app/events/[eventId]/event.css");
const gallery = read("src/app/events/[eventId]/me/gallery.module.css");
const selfie = read("src/app/events/[eventId]/me/face/SelfiePanel.tsx");
const squash = (s: string) => s.replace(/\s+/g, " ");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : /\.(tsx?|css)$/.test(path) ? [path] : [];
  });
}

/** The declarations of the first rule whose selector is exactly `selector`. */
function rule(source: string, selector: string): string {
  const at = source.indexOf(`${selector} {`);
  assert.ok(at >= 0, `${selector} rule exists`);
  return source.slice(at, source.indexOf("}", at));
}

const EVENT = {
  id: "10000000-0000-4000-8000-000000000001",
  slug: "e",
  name: "Test Event",
  startsAt: "2027-03-07T01:00:00Z",
  timezoneName: "Asia/Karachi",
  locationLabel: "Test Park",
  galleryMode: "paid",
  status: "published",
  publishedAt: null,
  brandPrimaryColor: "#c0392b",
  organizerName: "Test Club",
  organizerSlug: "o",
  hasLogo: false,
  hasCover: true,
  logoVersion: null,
  coverVersion: "v1",
};

/** The event header components, rendered for real (they import nothing from Next.js). */
function renderHeader(component: "EventHero" | "EventStrip", event: Record<string, unknown>): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import * as m from "./src/components/EventHeader.tsx";
    const [name, event] = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(m[name], { event }, createElement("p", null, "panel"))));
  `, JSON.stringify([component, event])], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("event page data and sign-in (P6-018 keeps P4-010)", () => {
  it("still loads the published event and the runner's session as before", () => {
    assert.match(page, /const eventId = parseUuid\(\(await params\)\.eventId\);\n\s*if \(!eventId\) notFound\(\);/);
    assert.match(page, /event = await publicClient\(\)\.get<PublicEvent>\(`\/v1\/events\/\$\{eventId\}`\);/);
    assert.match(page, /if \(error instanceof ApiError && error\.status === 404\) notFound\(\);\n\s*throw error;/);
    assert.match(page, /const participant = await currentParticipant\(eventId\);\n\s*const api = participant \? await participantApi\(\) : null;/);
    assert.match(page, /export const dynamic = "force-dynamic";/);
    assert.match(page, /import "\.\/event\.css";/);
  });

  it("shows the gallery only with a session, and hides Staff sign in from a signed-in runner", () => {
    assert.match(page, /const signedIn = participant !== null && api !== null;/);
    assert.match(page, /<PublicHeader onPhoto staffSignIn=\{!signedIn\} \/>/);
    assert.match(squash(page), /\{participant && api \? \( <> <EventStrip event=\{event\} \/> <RunnerGallery eventId=\{eventId\} eventName=\{event\.name\} participant=\{participant\} api=\{api\} query=\{query\} \/> <\/> \) : \( <> <EventHero event=\{event\}> <FindPhotos eventId=\{eventId\} query=\{query\} \/> <\/EventHero>/);
    assert.match(page, /<main className="hm-event__main" id="main-content">/);
    assert.match(page, /<PublicFooter \/>/);
  });

  it("keeps the email then code steps, their checks and their messages", () => {
    assert.match(page, /unpackChallenge\(\(await cookies\(\)\)\.get\(participantCookiePolicy\(\)\.challengeName\)\?\.value, eventId\) !== null;/);
    assert.match(page, /const codeStep = first\(query\.step\) === "code" && hasChallenge;/);
    assert.match(page, /const error = Object\.hasOwn\(ERRORS, errorKey\) \? ERRORS\[errorKey\] : undefined;/);
    assert.match(page, /const notice = Object\.hasOwn\(NOTICES, noticeKey\) \? NOTICES\[noticeKey\] : undefined;/);
    for (const text of [
      'invalid: "Enter the email address you registered with."',
      'rate_limited: "Too many attempts. Wait a few minutes and try again."',
      'unavailable: "Sign-in is not available right now. Try again later."',
      'expired: "That code request has ended. Ask for a new code."',
      'refused: "That code did not work. Check it and try again, or ask for a new code."',
      'const NOTICES: Record<string, string> = { signed_out: "You have signed out." };',
    ]) assert.ok(page.includes(text), text);
    assert.match(page, /\{notice \? <p className="flash notice" role="status">\{notice\}<\/p> : null\}\n\s*\{error \? <p className="flash error" role="alert" id=\{ERROR_ID\}>\{error\}<\/p> : null\}/);
  });

  it("keeps each form's action and fields, with each label tied to its field", () => {
    assert.match(page, /<form className="hm-find__form" action=\{verifyCode\.bind\(null, eventId\)\}>/);
    assert.match(page, /<form className="hm-find__form" action=\{requestCode\.bind\(null, eventId\)\}>/);
    assert.match(squash(page), /<label htmlFor="find-code">Sign-in code<\/label> <input id="find-code" className="hm-field__code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="\[0-9 \\-\]\{6,9\}" maxLength=\{9\} required autoFocus \{\.\.\.fieldError\(errorKey === "refused"\)\} \/>/);
    assert.match(squash(page), /<label htmlFor="find-email">Email you registered with<\/label> <input id="find-email" name="email" type="email" autoComplete="email" maxLength=\{320\} required \{\.\.\.fieldError\(errorKey === "invalid"\)\} \/>/);
    assert.match(page, /<button type="submit" className="hm-btn hm-btn--primary hm-find__submit">Show my photos<\/button>/);
    assert.match(page, /<button type="submit" className="hm-btn hm-btn--primary hm-find__submit">Email me a code<\/button>/);
    assert.match(squash(page), /No email\? Check spam, or <Link className="hm-link" href=\{`\/events\/\$\{eventId\}`\}>use a different email or ask for a new code<\/Link>\. A new code replaces the old one\./);
    assert.match(squash(page), /By signing in you agree to the <Link className="hm-link" href="\/terms">terms<\/Link>; see how we handle your data in the\{" "\} <Link className="hm-link" href="\/privacy">privacy policy<\/Link>\./);
    // The terms line sits under both steps: signing in finishes on the code step.
    assert.match(squash(page), /A new code replaces the old one\. <\/p> <Terms \/> <\/>/);
    assert.match(squash(page), /Email me a code<\/button> <\/form> <Terms \/> <\/>/);
    assert.match(squash(page), /<h2 id="benefits-title">What you get<\/h2> <ul className="hm-get__list"> <li>Every matched photo of you<\/li> <li>Watermarked previews<\/li> <li>Full-quality downloads<\/li> <\/ul>/);
  });
});

describe("the runner's gallery (P6-018 keeps P4-002, P5-011 and the selfie search)", () => {
  it("loads the photos, the face search and the offer together, per runner", () => {
    assert.match(page, /const session = \(await cookies\(\)\)\.get\(participantCookiePolicy\(\)\.sessionName\)\?\.value;/);
    assert.match(page, /const \[page, face, offer\] = await Promise\.all\(\[\n\s*loadGallery\(api, session, cursor\),\n\s*faceState\(api, session\),\n\s*loadOffer\(\),\n\s*\]\);/);
    assert.match(page, /const storageKey = `marathon-photo:selection:\$\{eventId\}:\$\{participant\.bibNumber\}`;/);
    assert.match(page, /const panelKey = `marathon-photo:selfie-panel:\$\{eventId\}:\$\{participant\.bibNumber\}`;/);
    assert.match(page, /const shop = galleryShop\(offer\?\.list, offer\?\.entitlements, page\.totalCount\);/);
    assert.match(page, /fewPhotos=\{page\.totalCount < FEW_PHOTOS\}/);
  });

  it("puts the bib, Your orders and Sign out on the runner's row", () => {
    assert.match(squash(page), /<div className="hm-who"> <span>Signed in, bib \{participant\.bibNumber\}<\/span> <Link className="hm-btn hm-btn--secondary hm-btn--small" href="\/participant\/orders">Your orders<\/Link> <GallerySignOut action=\{signOut\.bind\(null, eventId\)\} storageKey=\{storageKey\} \/> <\/div>/);
    assert.match(squash(page), /<h2 id="gallery-title">Your photos<\/h2> <p role="status">Gallery live · \{countText\}<\/p>/);
    assert.match(page, /const countText = `\$\{page\.totalCount\} \$\{page\.totalCount === 1 \? "photo" : "photos"\} found`;/);
  });

  it("keeps the buying view's wiring and the pager's addresses", () => {
    assert.match(squash(page), /photos=\{page\.items\.map\(\(\{ photoId, previewUrl, thumbnailUrl, foundByFace \}\) => \(\{ photoId, previewUrl, thumbnailUrl, foundByFace \}\)\)\} shop=\{shop\} eventId=\{eventId\} morePages=\{cursor !== undefined \|\| page\.nextCursor !== null\} storageKey=\{storageKey\} newOrderId=\{orderId\} packageOrderId=\{newOrderId\(\)\} buyNow=\{buyNow\} startCheckout=\{startCheckout\} getFreeAccess=\{buyPackage\} downloadPhoto=\{downloadPhoto\} hidePhoto=\{hidePhoto\} checkCoupon=\{checkCoupon\} classes=\{styles\}/);
    assert.match(page, /key=\{orderId\}/);
    assert.match(page, /\{cursor \? <Link className="hm-btn hm-btn--secondary" href=\{base\}>First page<\/Link> : null\}/);
    assert.match(page, /<Link className="hm-btn hm-btn--secondary" href=\{`\$\{base\}\?cursor=\$\{encodeURIComponent\(page\.nextCursor\)\}`\}>/);
    assert.match(page, /const base = `\/events\/\$\{eventId\}`;/);
  });

  it("points an empty gallery to the photos the runner already has (P6-054)", () => {
    assert.match(page, /const paidElsewhere = downloadablePhotos\(offer\?\.entitlements \?\? null, \[\]\)\.length > 0;/);
    assert.match(squash(page), /\{!cursor && paidElsewhere \? \( <p>Photos you already have are in <Link className="hm-link" href="\/participant\/orders">your orders<\/Link>\.<\/p> \) : null\}/);
  });

  it("keeps the wording of every gallery state", () => {
    assert.match(squash(page), /<h3 id="empty-title">\{cursor \? "No more photos" : "No photos matched your bib yet"\}<\/h3>/);
    assert.match(squash(page), /\? "You have reached the end of your photos\." : "Photos appear here once the organizer has matched and published them\. Check back later\."/);
    assert.match(page, /\{cursor \? <p><Link className="hm-link" href=\{base\}>Back to the first page<\/Link><\/p> : null\}/);
    assert.match(squash(page), /<section className="hm-find hm-find--state" aria-label="Your sign-in has ended"> \{who\} <p className="flash error" role="alert">Your sign-in has ended\. Sign out and ask for a new code\.<\/p>/);
    assert.match(squash(page), /Previews are watermarked\. Links expire after a few minutes; reload the page if one stops working\. Think a photo of you is missing\? <Link className="hm-link" href="\/contact">Contact support<\/Link> with your event and bib number\./);
    assert.match(squash(selfie), /<span> <strong>Missing some photos\?<\/strong> Optional: find photos where your bib is hidden by searching with a selfie\. <\/span>/);
  });
});

describe("event header (round 14 and 14b boards)", () => {
  it("draws the hero: cover in colour, All events, organizer, name, facts and the panel", () => {
    const html = renderHeader("EventHero", EVENT);
    assert.match(html, /<section class="hm-evhero hm-on-ink" aria-labelledby="event-title"><figure class="hm-photo hm-evhero__photo"><img src="\/events\/10000000-0000-4000-8000-000000000001\/branding\/cover\?v=v1" alt="" decoding="async" fetchPriority="high"\/><\/figure>/);
    assert.match(html, /<a class="hm-evback" href="\/#events">All events<\/a><p class="hm-evorg">Organized by Test Club<\/p><h1 id="event-title">Test Event<\/h1>/);
    assert.match(html, /<span>7 Mar 2027, 06:00 \(Asia\/Karachi\)<\/span>/);
    assert.match(html, /<span>Test Park<\/span>/);
    assert.match(html, /<span>Gallery live, paid<\/span>/);
    assert.match(html, /<div class="hm-evhero__card"><p>panel<\/p><\/div>/);
    assert.match(html, /<div class="hm-ribbon hm-evhero__ribbon" aria-hidden="true"><\/div><\/section>$/);
    // The organizer's colour no longer tints the page: the locked system is used.
    assert.doesNotMatch(html, /style=|--brand/);
  });

  it("leaves out a missing cover and place, and names each gallery mode", () => {
    const html = renderHeader("EventHero", { ...EVENT, hasCover: false, locationLabel: null, startsAt: null, galleryMode: "prepaid" });
    assert.doesNotMatch(html, /<figure|<img|Test Park/);
    assert.match(html, /<span>Not scheduled \(Asia\/Karachi\)<\/span>/);
    assert.match(html, /<span>Gallery live, prepaid<\/span>/);
    assert.match(renderHeader("EventHero", { ...EVENT, galleryMode: "free" }), /<span>Gallery live, free<\/span>/);
  });

  it("draws the signed-in strip with the logo tile, or the initials without a logo", () => {
    const withLogo = renderHeader("EventStrip", { ...EVENT, hasLogo: true, logoVersion: "l1" });
    assert.match(withLogo, /<section class="hm-evhero hm-evstrip hm-on-ink" aria-labelledby="event-title">/);
    assert.match(withLogo, /<span class="hm-evlogo"><img src="\/events\/10000000-0000-4000-8000-000000000001\/branding\/logo\?v=l1" alt="Test Event logo" decoding="async"\/><\/span>/);
    assert.match(withLogo, /<h1 id="event-title">Test Event<\/h1><p><span>7 Mar 2027, 06:00<\/span><span><span class="visually-hidden">, <\/span>Test Park<\/span><\/p>/);
    const initials = renderHeader("EventStrip", { ...EVENT, hasCover: false, locationLabel: null });
    assert.match(initials, /<span class="hm-evlogo" aria-hidden="true">TE<\/span>/);
    assert.doesNotMatch(initials, /<figure|Test Park/);
  });
});

describe("event page styles from the board", () => {
  it("runs edge to edge with the footer at the bottom", () => {
    assert.match(rule(css, ".hm.hm-event"), /min-height: 100dvh/);
    assert.match(rule(css, ".hm-event__main"), /max-width: none; margin: 0; padding: 0;/);
  });

  it("sets the hero, the panel on the start line and what you get", () => {
    assert.match(rule(css, ".hm-evhero__photo"), /inset: 0 0 0 30%/);
    assert.match(rule(css, ".hm-evhero__grid"), /grid-template-columns: minmax\(0, 7fr\) minmax\(0, 5fr\)/);
    assert.match(rule(css, ".hm-evhero__card"), /margin-bottom: calc\(-1 \* var\(--space-3xl\)\)/);
    assert.match(rule(css, ".hm .hm-evhero h1"), /max-width: 11ch; font-size: clamp\(3rem, 4\.4vw \+ 1rem, 6rem\)/);
    assert.match(rule(css, ".hm-get__list"), /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
    assert.match(rule(css, ".hm-get__list li"), /border-top: var\(--rule-bar\) solid var\(--color-ink\)/);
    assert.match(rule(css, ".hm-field input[aria-invalid=\"true\"], .hm-field input[aria-invalid=\"true\"]:hover"), /border-color: var\(--color-error\)/);
    assert.match(rule(css, ".hm-event .flash.error"), /border-color: var\(--color-error\)/);
  });

  it("keeps the photos in colour with the board's selection outline, and the ink buy bar", () => {
    assert.doesNotMatch(gallery, /grayscale|mix-blend/);
    assert.match(rule(gallery, ".item:has(input[type=\"checkbox\"]:checked) .tile"), /outline-color: var\(--color-ink\)/);
    // A ticked photo still shows the focus ring: the focus rule matches its selection rule's weight.
    assert.match(rule(gallery, ".tile:focus-visible,\n.item:has(input[type=\"checkbox\"]:checked) .tile:focus-visible"), /outline: var\(--rule-bar\) solid var\(--color-focus\)/);
    assert.match(rule(gallery, ".bar"), /position: sticky;[\s\S]*background: var\(--color-ink\);/);
    assert.match(rule(gallery, ".bar .barButtons button"), /background: var\(--color-accent\)/);
    assert.match(rule(gallery, ".item .pick button:global(.secondary)"), /color: var\(--color-muted\)[\s\S]*text-decoration: underline/);
  });

  it("ships none of the event board's sample content", () => {
    // The photo discovery page's photo is of bib 6331; the board's signed-in line is a sample.
    const samples = /Rivertown Runners|City Half Marathon|Liberty Market|Signed in, bib 6331|PKR 500 each|PKR 2,500|PKR 1,000/;
    for (const path of sources(join(WEB, "src"))) assert.doesNotMatch(readFileSync(path, "utf8"), samples, path);
    assert.doesNotMatch(header + page, /fotosho preview/);
  });
});
