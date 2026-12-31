import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../src/lib/contact.ts";

const read = (path: string) => readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");
const source = read("app/contact/page.tsx");

describe("contact details (owner decision 15 Dec 2026)", () => {
  it("are the ones the owner gave", () => {
    assert.equal(CONTACT_EMAIL, "hello@fotosho.co");
    assert.equal(WHATSAPP_URL, "https://wa.me/923353375048");
    assert.equal(WHATSAPP_DISPLAY.replace(/\s/g, ""), "+923353375048");
  });

  it("stand under the message form, which goes through the site's own action (P6-063)", () => {
    // The page's own <form> is the event search, a GET to /#events (P6-048).
    assert.match(source, /<HelpForm action=\{sendMessage\} \/>/);
    assert.match(source, /import \{ sendMessage \} from "\.\/actions\.ts";/);
    assert.equal(source.match(/<form/g)?.length, 1);
    assert.match(source, /<form className="hm-help-find__form" method="get" action="\/#events" role="search"/);
    assert.match(source, /href=\{`mailto:\$\{CONTACT_EMAIL\}`\}/);
    assert.match(source, /href=\{WHATSAPP_URL\} target="_blank" rel="noopener noreferrer"/);
    assert.match(read("components/HelpForm.tsx"), /Never send us your sign-in code\./);
  });

  it("show on every public page and the organizers page", () => {
    assert.match(read("components/PublicChrome.tsx"), /mailto:\$\{CONTACT_EMAIL\}/);
    assert.match(read("app/organizers/page.tsx"), /href=\{WHATSAPP_URL\}/);
  });

  it("tell screen-reader users that the WhatsApp link opens a new tab", () => {
    for (const page of ["app/contact/page.tsx", "app/organizers/page.tsx"]) {
      const text = read(page);
      const link = text.slice(text.indexOf("<a href={WHATSAPP_URL}"), text.indexOf("</a>", text.indexOf("<a href={WHATSAPP_URL}")));
      assert.match(link, /target="_blank"/, page);
      assert.match(link, /<span className="visually-hidden"> \(opens in a new tab\)<\/span>/, page);
    }
  });
});

describe("sign-in wording (owner decision 15 Dec 2026)", () => {
  it("says runners sign in with a code sent to their registered email, not with their bib", () => {
    for (const page of ["app/privacy/page.tsx", "app/terms/page.tsx"]) {
      const text = read(page);
      assert.doesNotMatch(text, /signed in with your bib number|Sign in only with your own bib number/, page);
      assert.match(text, /one-time code/, page);
    }
  });
});
