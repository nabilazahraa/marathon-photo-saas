import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

const source = readFileSync(new URL("../src/app/contact/page.tsx", import.meta.url), "utf8");

describe("contact form (P4-002, owner decision 8 Dec 2026)", () => {
  it("cannot send anything until a support channel exists", () => {
    const form = source.slice(source.indexOf("<form"), source.indexOf("</form>"));
    assert.ok(form.length > 0, "the contact page shows a form");
    // No action, method or server action: a submit could only reload this page.
    assert.doesNotMatch(form, /\baction=|\bmethod=|formAction/);
    // A disabled fieldset blocks input and submission; no field has a name to send.
    assert.match(form, /<fieldset disabled>/);
    assert.doesNotMatch(form, /\bname=/);
    assert.doesNotMatch(source, /"use server"|from "\.\/actions/);
  });

  it("tells runners the form cannot be sent and where to go instead", () => {
    assert.match(source, /role="note" id="contact-form-status"/);
    assert.match(source, /aria-describedby="contact-form-status"/);
    assert.match(source, /cannot be sent\. For now, contact the organizer of your\s+event\./);
  });
});
