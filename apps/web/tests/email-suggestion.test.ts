import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { suggestEmail } from "../src/lib/email-suggestion.ts";

const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");

describe("email provider suggestion (P6-064)", () => {
  it("corrects common typos and keeps the name as typed", () => {
    for (const [typed, meant] of [
      ["gmail.cpom", "gmail.com"], ["gmial.com", "gmail.com"], ["gmail.con", "gmail.com"], ["gmail.co", "gmail.com"],
      ["gmail", "gmail.com"], ["gmailcom", "gmail.com"], ["gnail.com", "gmail.com"], ["GMAIL.COM.", "gmail.com"], ["gmail.pk", "gmail.com"],
      ["gmail.com.pk", "gmail.com"], ["yaho.com", "yahoo.com"], ["yahoo.co", "yahoo.com"], ["yhaoo.com", "yahoo.com"],
      ["hotmial.com", "hotmail.com"], ["hotmail.con", "hotmail.com"], ["hotnail.com", "hotmail.com"], ["outlok.com", "outlook.com"],
      ["outlook.cm", "outlook.com"], ["iclod.com", "icloud.com"],
    ]) assert.equal(suggestEmail(`Run.Ner+1@${typed}`), `Run.Ner+1@${meant}`, typed);
    assert.equal(suggestEmail("  runner@gmal.com "), "runner@gmail.com");
  });

  it("says nothing about real addresses, however close they look", () => {
    for (const domain of [
      "gmail.com", "Gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com", "ymail.com", "mail.com", "email.com",
      "googlemail.com", "live.com", "me.com", "gmx.com", "gmx.net", "aol.com", "zoho.com", "proton.me", "protonmail.com",
      "yahoo.co.uk", "yahoo.com.pk", "yahoo.fr", "yahoo.in", "hotmail.co.uk", "hotmail.fr", "outlook.sa", "yandex.com",
      "fotosho.co", "example.com", "example.invalid", "nust.edu.pk", "karachiclub.com", "hushmail.com", "qq.com",
    ]) assert.equal(suggestEmail(`runner@${domain}`), null, domain);
  });

  it("says nothing about what is not an address yet", () => {
    for (const value of ["", "runner", "@gmial.com", "runner@", "runner@g", "runner@gma", "run ner@gmial.com", `${"a".repeat(320)}@gmial.com`]) {
      assert.equal(suggestEmail(value), null, value.slice(0, 20));
    }
  });

  it("sits under the event sign-in email, offers a button and never submits or sends anything", () => {
    assert.match(read("src/app/events/[eventId]/page.tsx"), /<EmailSuggestion inputId="find-email" \/>\n\s*<\/div>\n\s*<button type="submit"[^>]*>Email me a code/);
    const component = read("src/components/EmailSuggestion.tsx");
    assert.match(component, /<div className="hm-suggest" role="status">/);
    assert.match(component, /<button type="button" onClick=\{accept\}>/);
    assert.doesNotMatch(component + read("src/lib/email-suggestion.ts"), /fetch\(|submit\(|preventDefault|localStorage|sessionStorage|console\./);
  });
});
