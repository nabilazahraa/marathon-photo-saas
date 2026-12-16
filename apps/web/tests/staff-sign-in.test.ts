import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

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

  it("marks the fields a refusal is about and points them at the message", () => {
    assert.match(page, /signin_failed: \["email", "password"\]/);
    assert.match(page, /password_rejected: \["newPassword", "confirmPassword"\]/);
    assert.match(page, /passwords_differ: \["newPassword", "confirmPassword"\]/);
    assert.match(page, /reset_code_rejected: \["code"\]/);
    assert.match(page, /id=\{FLASH_ID\} role=/);
    assert.match(page, /"aria-invalid": invalid \|\| undefined/);
    // Every label names its input.
    for (const name of page.matchAll(/check\("(\w+)"/g)) assert.ok(page.includes(`htmlFor="auth-${name[1]}"`), name[1]);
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
    assert.match(squash(page), /Photograph, cropped and tinted:\{" "\} <a href="https:\/\/commons\.wikimedia\.org\/wiki\/File:Chicago_2005_marathon_start\.jpg">Richard Smith<\/a>\{" "\} \(<a href="https:\/\/creativecommons\.org\/licenses\/by\/2\.0\/">CC BY 2\.0<\/a>\), via Wikimedia Commons\./);
    const photo = join(WEB, "public/img/auth/start-line.jpg");
    assert.ok(existsSync(photo) && statSync(photo).size > 100_000);
    assert.match(page, /src="\/img\/auth\/start-line\.jpg" width=\{1600\} height=\{1200\} alt="Runners packed behind a city marathon start line"/);
  });

  it("has a quiet footer with the public footer's six links and an optional credit", () => {
    const quiet = chrome.slice(chrome.indexOf("export function QuietFooter"));
    const publicFooter = chrome.slice(chrome.indexOf("export function PublicFooter"), chrome.indexOf("export function QuietFooter"));
    const links = (src: string) => [...src.matchAll(/<li><Link href="([^"]+)">([^<]+)<\/Link><\/li>/g)].map((m) => `${m[1]} ${m[2]}`);
    assert.deepEqual(links(quiet), ["/about About", "/organizers For organizers", "/photo-discovery Photo discovery", "/privacy Privacy", "/terms Terms", "/contact Contact"]);
    assert.deepEqual(links(quiet), links(publicFooter));
    assert.match(quiet, /<footer className="hm-foot">/);
    assert.match(quiet, /<Link className="hm-foot__lockup" href="\/" aria-label="Fotosho home">/);
    assert.match(quiet, /© \{new Date\(\)\.getFullYear\(\)\} fotosho/);
    assert.match(quiet, /\{credits \? <p className="hm-foot__small hm-foot__credit">\{credits\}<\/p> : null\}/);
  });
});
