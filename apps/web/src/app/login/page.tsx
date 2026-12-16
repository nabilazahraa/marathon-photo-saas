import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Brand } from "../../components/Brand.tsx";
import type { SearchParams } from "../../components/Flash.tsx";
import { QuietFooter } from "../../components/PublicChrome.tsx";
import { getAuthAdapter } from "../../lib/auth/adapter.ts";
import { NOTICES, readFlash } from "../../lib/notices.ts";
import { completeReset, requestReset, setNewPassword, signInWithPassword } from "../../server/auth-actions.ts";
import { PENDING_COOKIE, currentSession } from "../../server/session.ts";
import "./login.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Staff sign-in · Fotosho" };

// These codes report a refusal, so they are shown in the error style.
const REFUSALS = new Set(["signin_failed", "signin_unavailable", "password_rejected", "passwords_differ",
  "reset_code_rejected", "reset_failed", "reset_unavailable", "new_password_ended", "new_password_saved"]);
// The fields a refusal is about: they are marked invalid and described by the message.
const INVALID_FIELDS: Record<string, readonly string[]> = {
  signin_failed: ["email", "password"],
  password_rejected: ["newPassword", "confirmPassword"],
  passwords_differ: ["newPassword", "confirmPassword"],
  reset_code_rejected: ["code"],
};
const PASSWORD_RULES = "Use at least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol.";
const TITLES = {
  "sign-in": "Staff sign-in",
  "new-password": "Choose a new password",
  reset: "Reset your password",
  "reset-code": "Enter your code",
} as const;
const FLASH_ID = "auth-flash";

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function PhotoCredit() {
  return (
    <>
      Photograph, cropped and tinted:{" "}
      <a href="https://commons.wikimedia.org/wiki/File:Chicago_2005_marathon_start.jpg">Richard Smith</a>{" "}
      (<a href="https://creativecommons.org/licenses/by/2.0/">CC BY 2.0</a>), via Wikimedia Commons.
    </>
  );
}

export default async function LoginPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  if (await currentSession()) redirect("/dashboard");
  const params = await searchParams;
  const available = getAuthAdapter() !== null;
  // The step is shown only while this browser holds an attempt; the server still checks it.
  const held = Boolean((await cookies()).get(PENDING_COOKIE)?.value);
  const requested = first(params.step);
  const step = requested === "reset" ? "reset"
    : held && (requested === "new-password" || requested === "reset-code") ? requested
    : "sign-in";
  // A step opened after its attempt expired says so, in place of any message meant for that step.
  const ended = !held && (requested === "new-password" || requested === "reset-code");
  const notice = ended ? NOTICES.step_ended : readFlash(params).notice;
  const code = first(params.notice) ?? "";
  const refused = ended || REFUSALS.has(code);
  const invalidFields = notice && !ended ? INVALID_FIELDS[code] ?? [] : [];
  // Props for a field: marked invalid, and described by the message, when the refusal is about it.
  const check = (name: string, hint?: string) => {
    const invalid = invalidFields.includes(name);
    const describedBy = [invalid ? FLASH_ID : null, hint ?? null].filter(Boolean).join(" ");
    return { id: `auth-${name}`, name, "aria-invalid": invalid || undefined, "aria-describedby": describedBy || undefined };
  };
  return (
    <div className="hm hm-auth-page">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <div className="hm-auth">
        <div className="hm-auth__card">
          <header className="hm-auth__side hm-on-ink">
            <figure className="hm-photo hm-auth__photo">
              <img src="/img/auth/start-line.jpg" width={1600} height={1200} alt="Runners packed behind a city marathon start line" fetchPriority="high" />
            </figure>
            <div className="hm-auth__bar">
              <Brand />
              <Link className="hm-auth__back" href="/#events">Back to events</Link>
            </div>
            <div className="hm-auth__intro">
              <p className="hm-auth__slogan">Behind every finish line.</p>
              <p>For event organizers and their photography teams.</p>
            </div>
          </header>
          <main className="hm-auth__main" id="main-content">
            <div className="hm-auth__panel">
              <h1>{TITLES[step]}</h1>
              {notice ? (
                <p className={refused ? "hm-flash hm-flash--error" : "hm-flash"} id={FLASH_ID} role={refused ? "alert" : "status"}>{notice}</p>
              ) : null}
              {!available ? (
                <>
                  <div className="hm-flash hm-flash--error" role="alert">
                    <strong>Sign-in is unavailable.</strong> Ask the operator to check the authentication configuration.
                  </div>
                  <Link className="hm-link" href="/#events">Back to events</Link>
                </>
              ) : step === "new-password" ? (
                <>
                  <p className="hm-auth__lead">You signed in with a temporary password. Choose your own to finish.</p>
                  <form className="hm-form" action={setNewPassword}>
                    <div className="hm-field">
                      <label htmlFor="auth-newPassword">New password</label>
                      <input {...check("newPassword", "auth-newPassword-hint")} type="password" autoComplete="new-password" minLength={8} maxLength={256} required autoFocus />
                      <p className="hm-field__hint" id="auth-newPassword-hint">{PASSWORD_RULES}</p>
                    </div>
                    <div className="hm-field">
                      <label htmlFor="auth-confirmPassword">Confirm new password</label>
                      <input {...check("confirmPassword")} type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                    </div>
                    <button type="submit" className="hm-btn hm-btn--primary hm-auth__submit">Save and sign in</button>
                  </form>
                  <Link className="hm-link" href="/login">Start again</Link>
                </>
              ) : step === "reset" ? (
                <>
                  <p className="hm-auth__lead">Enter the email you sign in with. If it belongs to a staff account, we will email it a 6-digit code.</p>
                  <form className="hm-form" action={requestReset}>
                    <div className="hm-field">
                      <label htmlFor="auth-email">Email</label>
                      <input {...check("email")} type="email" autoComplete="username" maxLength={128} required autoFocus />
                    </div>
                    <button type="submit" className="hm-btn hm-btn--primary hm-auth__submit">Email me a code</button>
                  </form>
                  <Link className="hm-link" href="/login">Back to sign-in</Link>
                </>
              ) : step === "reset-code" ? (
                <>
                  <p className="hm-auth__lead">
                    If that email belongs to a staff account, we have emailed it a 6-digit code. Enter it with your new password.
                  </p>
                  <form className="hm-form" action={completeReset}>
                    <div className="hm-field">
                      <label htmlFor="auth-code">Code</label>
                      <input {...check("code")} className="hm-field__code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 \-]{6,9}" maxLength={9} required autoFocus />
                    </div>
                    <div className="hm-field">
                      <label htmlFor="auth-newPassword">New password</label>
                      <input {...check("newPassword", "auth-newPassword-hint")} type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                      <p className="hm-field__hint" id="auth-newPassword-hint">{PASSWORD_RULES}</p>
                    </div>
                    <div className="hm-field">
                      <label htmlFor="auth-confirmPassword">Confirm new password</label>
                      <input {...check("confirmPassword")} type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                    </div>
                    <button type="submit" className="hm-btn hm-btn--primary hm-auth__submit">Change password</button>
                  </form>
                  <Link className="hm-link" href="/login?step=reset">Ask for a new code</Link>
                </>
              ) : (
                <>
                  <form className="hm-form" action={signInWithPassword}>
                    <div className="hm-field">
                      <label htmlFor="auth-email">Email</label>
                      <input {...check("email")} type="email" autoComplete="username" maxLength={128} required autoFocus />
                    </div>
                    <div className="hm-field">
                      <label htmlFor="auth-password">Password</label>
                      <input {...check("password")} type="password" autoComplete="current-password" maxLength={256} required />
                    </div>
                    <button type="submit" className="hm-btn hm-btn--primary hm-auth__submit">Sign in</button>
                  </form>
                  <Link className="hm-link" href="/login?step=reset">Forgot your password?</Link>
                  <div className="hm-auth__note">
                    <h2>Looking for your race photos?</h2>
                    <p>Runners don’t need a staff account. Find your event, then verify the email you registered with.</p>
                    <Link className="hm-link" href="/#events">Find your event</Link>
                  </div>
                </>
              )}
            </div>
          </main>
        </div>
      </div>
      <QuietFooter credits={<PhotoCredit />} />
    </div>
  );
}
