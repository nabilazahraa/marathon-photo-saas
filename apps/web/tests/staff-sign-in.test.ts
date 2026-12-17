import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { FLASH_ID, fieldProps, invalidFieldsFor } from "../src/app/login/fields.ts";

// P6-016: staff sign-in rebuilt from the approved round 12 and 12b boards. A visual rebuild:
// every step, server action, field limit and message stays as it was.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const page = readFileSync(join(WEB, "src/app/login/page.tsx"), "utf8");
const chrome = readFileSync(join(WEB, "src/components/PublicChrome.tsx"), "utf8");
const squash = (s: string) => s.replace(/\s+/g, " ");

/** The JSX of one step, from its condition to the next one. */
function step(start: string, end: string): string {
  const from = page.indexOf(start);
  assert.ok(from >= 0, `${start} found`);
  const to = page.indexOf(end, from + start.length);
  return page.slice(from, to < 0 ? undefined : to);
}

describe("staff sign-in (P6-016)", () => {
  it("keeps the session redirect, the step rules and the refusal codes", () => {
    assert.match(page, /if \(await currentSession\(\)\) redirect\("\/dashboard"\);/);
    assert.match(squash(page), /const step = requested === "reset" \? "reset" : held && \(requested === "new-password" \|\| requested === "reset-code"\) \? requested : "sign-in";/);
    assert.match(page, /const ended = !held && \(requested === "new-password" \|\| requested === "reset-code"\);/);
    assert.match(page, /const notice = ended \? NOTICES\.step_ended : readFlash\(params\)\.notice;/);
    for (const code of ["signin_failed", "signin_unavailable", "password_rejected", "passwords_differ", "reset_code_rejected",
      "reset_failed", "reset_unavailable", "new_password_ended", "new_password_saved"]) {
      assert.ok(page.includes(`"${code}"`), code);
    }
    assert.match(page, /role=\{refused \? "alert" : "status"\}/);
    assert.match(page, /export const metadata = \{ title: "Staff sign-in · Fotosho" \};/);
  });

  it("keeps every step's title, server action, fields, limits and links", () => {
    for (const title of ["Staff sign-in", "Choose a new password", "Reset your password", "Enter your code"]) assert.ok(page.includes(`"${title}"`), title);
    const signIn = step("action={signInWithPassword}", "</form>");
    assert.match(signIn, /check\("email"\)\} type="email" autoComplete="username" maxLength=\{128\} required autoFocus/);
    assert.match(signIn, /check\("password"\)\} type="password" autoComplete="current-password" maxLength=\{256\} required/);
    assert.match(signIn, />Sign in<\/button>/);
    const fresh = step('step === "new-password"', 'step === "reset"');
    assert.match(fresh, /action=\{setNewPassword\}/);
    assert.match(fresh, /check\("newPassword", "auth-newPassword-hint"\)\} type="password" autoComplete="new-password" minLength=\{8\} maxLength=\{256\} required autoFocus/);
    assert.match(fresh, /check\("confirmPassword"\)\} type="password" autoComplete="new-password" minLength=\{8\} maxLength=\{256\} required/);
    assert.match(fresh, /You signed in with a temporary password\. Choose your own to finish\./);
    assert.match(fresh, />Save and sign in<\/button>[\s\S]*href="\/login">Start again</);
    const reset = step('step === "reset" ?', 'step === "reset-code"');
    assert.match(reset, /action=\{requestReset\}/);
    assert.match(reset, /check\("email"\)\} type="email" autoComplete="username" maxLength=\{128\} required autoFocus/);
    assert.match(reset, /If it belongs to a staff account, we will email it a 6-digit code\./);
    assert.match(reset, />Email me a code<\/button>[\s\S]*href="\/login">Back to sign-in</);
    const code = step('step === "reset-code" ?', "Forgot your password?");
    assert.match(code, /action=\{completeReset\}/);
    assert.match(code, /inputMode="numeric" autoComplete="one-time-code" pattern="\[0-9 \\-\]\{6,9\}" maxLength=\{9\} required autoFocus/);
    assert.match(squash(code), /we have emailed it a 6-digit code\. Enter it with your new password\./);
    assert.match(code, />Change password<\/button>[\s\S]*href="\/login\?step=reset">Ask for a new code</);
    assert.equal(page.match(/\{PASSWORD_RULES\}/g)?.length, 2, "the password rules show under both new-password fields");
    assert.match(page, /href="\/login\?step=reset">Forgot your password\?</);
  });

  it("gives every input its form name and a matching id, and marks only the fields a refusal is about", () => {
    // The server actions read these names; losing one would make every submit fail.
    assert.deepEqual(fieldProps("email", []), { id: "auth-email", name: "email" });
    assert.deepEqual(fieldProps("newPassword", [], "auth-newPassword-hint"), { id: "auth-newPassword", name: "newPassword", "aria-describedby": "auth-newPassword-hint" });
    assert.deepEqual(fieldProps("password", ["email", "password"]), { id: "auth-password", name: "password", "aria-invalid": true, "aria-describedby": FLASH_ID });
    assert.deepEqual(fieldProps("newPassword", ["newPassword"], "auth-newPassword-hint"),
      { id: "auth-newPassword", name: "newPassword", "aria-invalid": true, "aria-describedby": `${FLASH_ID} auth-newPassword-hint` });
    assert.deepEqual(invalidFieldsFor("signin_failed", true, false), ["email", "password"]);
    assert.deepEqual(invalidFieldsFor("password_rejected", true, false), ["newPassword", "confirmPassword"]);
    assert.deepEqual(invalidFieldsFor("passwords_differ", true, false), ["newPassword", "confirmPassword"]);
    assert.deepEqual(invalidFieldsFor("reset_code_rejected", true, false), ["code"]);
    assert.deepEqual(invalidFieldsFor("signin_failed", false, false), [], "no message shown, nothing marked");
    assert.deepEqual(invalidFieldsFor("reset_code_rejected", true, true), [], "an expired step marks nothing");
    assert.deepEqual(invalidFieldsFor("password_reset", true, false), []);
  });

  it("wires every input through those props, with its label, and renders every id it points at", () => {
    const inputs = [...page.matchAll(/<input ([^>]*)\/>/g)].map((m) => m[1]!);
    assert.equal(inputs.length, 8, "two sign-in, two new-password, one reset, three reset-code inputs");
    for (const input of inputs) {
      assert.match(input, /^\{\.\.\.check\("(\w+)"(, "auth-\w+-hint")?\)\} /, input);
      assert.ok(!/\b(name|id)=/.test(input), `name and id come only from check(): ${input}`);
    }
    for (const [, name, hint] of page.matchAll(/check\("(\w+)"(?:, "([\w-]+)")?\)/g)) {
      assert.ok(page.includes(`htmlFor="auth-${name}"`), `label for ${name}`);
      if (hint) assert.ok(page.includes(`id="${hint}"`), `hint ${hint} rendered`);
    }
    assert.match(page, /\{notice \? \(\s*<p className=\{refused \? "hm-auth__flash hm-auth__flash--error" : "hm-auth__flash"\} id=\{FLASH_ID\} role=\{refused \? "alert" : "status"\}>\{notice\}<\/p>/);
    assert.match(page, /const invalidFields = invalidFieldsFor\(code, Boolean\(notice\), ended\);/);
    assert.ok(!/noValidate/i.test(page), "native validation stays on");
    assert.equal(page.match(/redirect\(/g)?.length, 1, "the only redirect is the signed-in one");
  });

  it("pins each step's exact fields, labels and hint ids within that step", () => {
    // The server actions read these names (auth-actions.ts); each step must render its own labels and hints.
    const steps: Array<[string, string, string, string[]]> = [
      ["new-password", 'step === "new-password"', 'step === "reset" ?', ["newPassword", "confirmPassword"]],
      ["reset", 'step === "reset" ?', 'step === "reset-code" ?', ["email"]],
      ["reset-code", 'step === "reset-code" ?', "action={signInWithPassword}", ["code", "newPassword", "confirmPassword"]],
      ["sign-in", "action={signInWithPassword}", "Forgot your password?", ["email", "password"]],
    ];
    for (const [label, start, end, names] of steps) {
      const slice = step(start, end);
      const calls = [...slice.matchAll(/check\("(\w+)"(?:, "([\w-]+)")?\)/g)];
      assert.deepEqual(calls.map((m) => m[1]), names, `${label} fields`);
      for (const [, name, hint] of calls) {
        assert.ok(slice.includes(`htmlFor="auth-${name}"`), `${label}: label for ${name}`);
        if (hint) assert.ok(slice.includes(`id="${hint}"`), `${label}: hint ${hint} rendered in the same step`);
      }
    }
  });

  it("says sign-in is unavailable when no adapter is configured", () => {
    const unavailable = step("{!available ? (", 'step === "new-password"');
    assert.match(unavailable, /role="alert"/);
    assert.match(squash(unavailable), /Sign-in is unavailable\.<\/strong> Ask the operator to check the authentication configuration\./);
    assert.match(unavailable, /href="\/#events">Back to events</);
  });

  it("follows the board: photo side, runner note, quiet footer, no public header", () => {
    assert.ok(!page.includes("PublicHeader"), "the card carries the lockup and Back to events");
    assert.match(page, /<div className="hm hm-auth-page">\s*<a className="skip-link" href="#main-content">Skip to content<\/a>/);
    assert.match(page, /<main className="hm-auth__main" id="main-content">/);
    assert.match(page, /<h1>\{TITLES\[step\]\}<\/h1>/);
    assert.match(page, /className="hm-auth__slogan">Behind every finish line\.</);
    assert.match(page, /For event organizers and their photography teams\./);
    assert.match(page, /<Brand \/>\s*<Link className="hm-auth__back" href="\/#events">Back to events<\/Link>/);
    assert.match(page, /Runners don’t need a staff account\. Find your event, then verify the email you registered with\./);
    assert.match(page, /href="\/#events">Find your event</);
    assert.ok(!page.includes("later release"), "the old runner note is gone");
    assert.match(page, /<QuietFooter credits=\{<PhotoCredit \/>\} \/>/);
  });

  it("credits the photograph and ships it", () => {
    assert.match(squash(page), /Photograph, cropped and tinted:\{" "\} <a href="https:\/\/commons\.wikimedia\.org\/wiki\/File:Chicago_2005_marathon_start\.jpg">Chicago 2005 marathon start<\/a> by Richard Smith\{" "\} \(<a href="https:\/\/creativecommons\.org\/licenses\/by\/2\.0\/">CC BY 2\.0<\/a>\), via Wikimedia Commons\./);
    const photo = join(WEB, "public/img/auth/start-line.jpg");
    assert.ok(existsSync(photo) && statSync(photo).size > 100_000);
    assert.match(page, /src="\/img\/auth\/start-line\.jpg" srcSet="\/img\/auth\/start-line-800\.jpg 800w, \/img\/auth\/start-line\.jpg 1600w" sizes="[^"]+" width=\{1600\} height=\{1200\} alt="Marathon runners filling a city street, seen from above"/);
    assert.ok(existsSync(join(WEB, "public/img/auth/start-line-800.jpg")));
  });

  it("has a quiet footer with the public footer's six links and an optional credit", () => {
    const quiet = chrome.slice(chrome.indexOf("export function QuietFooter"));
    const publicFooter = chrome.slice(chrome.indexOf("export function PublicFooter"), chrome.indexOf("export function QuietFooter"));
    // P6-036: the public footer can mark the current page's link; the quiet footer does not.
    const links = (src: string) => [...src.matchAll(/<li><Link href="([^"]+)"(?: aria-current=\{here\("[a-z-]+"\)\})?>([^<]+)<\/Link><\/li>/g)].map((m) => `${m[1]} ${m[2]}`);
    assert.deepEqual(links(quiet), ["/about About", "/organizers For organizers", "/photo-discovery Photo discovery", "/privacy Privacy", "/terms Terms", "/contact Contact"]);
    assert.deepEqual(links(quiet), links(publicFooter));
    assert.match(quiet, /<footer className="hm-foot">/);
    assert.match(quiet, /<Link className="hm-foot__lockup" href="\/" aria-label="Fotosho home">/);
    assert.match(quiet, /© \{new Date\(\)\.getFullYear\(\)\} fotosho/);
    assert.match(quiet, /\{credits \? <p className="hm-foot__small hm-foot__credit">\{credits\}<\/p> : null\}/);
  });
});
