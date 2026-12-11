import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { SearchParams } from "../../components/Flash.tsx";
import { Icon } from "../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { getAuthAdapter } from "../../lib/auth/adapter.ts";
import { NOTICES, readFlash } from "../../lib/notices.ts";
import { completeReset, requestReset, setNewPassword, signInWithPassword } from "../../server/auth-actions.ts";
import { PENDING_COOKIE, currentSession } from "../../server/session.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Staff sign-in · Marathon Photo" };

// These codes report a refusal, so they are shown in the error style.
const REFUSALS = new Set(["signin_failed", "signin_unavailable", "password_rejected", "passwords_differ",
  "reset_code_rejected", "reset_failed", "reset_unavailable", "new_password_ended", "new_password_saved"]);
const PASSWORD_RULES = "Use at least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol.";
const TITLES = {
  "sign-in": "Staff sign-in",
  "new-password": "Choose a new password",
  reset: "Reset your password",
  "reset-code": "Enter your code",
} as const;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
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
  const refused = ended || REFUSALS.has(first(params.notice) ?? "");
  return (
    <>
      <PublicHeader />
      <main className="auth-main" id="main-content">
        <div className="auth-grid">
          <div className="auth-intro">
            <p className="eyebrow">STAFF WORKSPACE</p>
            <h1>Behind every finish line.</h1>
            <p>For event organizers and their photography teams.</p>
          </div>
          <div className="auth-panel">
            <span className="empty-icon" style={{ margin: 0 }}><Icon name="lock" size={26} /></span>
            <h2>{TITLES[step]}</h2>
            {notice ? (
              <p className={refused ? "flash error" : "flash notice"} role={refused ? "alert" : "status"}>{notice}</p>
            ) : null}
            {!available ? (
              <div className="auth-notice">
                <p><strong>Sign-in is unavailable</strong>Ask the operator to check the authentication configuration.</p>
              </div>
            ) : step === "new-password" ? (
              <>
                <p>
                  You signed in with a temporary password. Choose your own to finish. {PASSWORD_RULES}
                </p>
                <form action={setNewPassword} style={{ marginTop: 14 }}>
                  <label>
                    New password
                    <input name="newPassword" type="password" autoComplete="new-password" minLength={8} maxLength={256} required autoFocus />
                  </label>
                  <label style={{ marginTop: 10 }}>
                    Confirm new password
                    <input name="confirmPassword" type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                  </label>
                  <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                    Save and sign in <Icon name="arrow" size={17} />
                  </button>
                </form>
                <Link className="auth-back" href="/login">← Start again</Link>
              </>
            ) : step === "reset" ? (
              <>
                <p>Enter the email you sign in with. If it belongs to a staff account, we will email it a 6-digit code.</p>
                <form action={requestReset} style={{ marginTop: 14 }}>
                  <label>
                    Email
                    <input name="email" type="email" autoComplete="username" maxLength={128} required autoFocus />
                  </label>
                  <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                    Email me a code <Icon name="arrow" size={17} />
                  </button>
                </form>
                <Link className="auth-back" href="/login">← Back to sign-in</Link>
              </>
            ) : step === "reset-code" ? (
              <>
                <p>
                  If that email belongs to a staff account, we have emailed it a 6-digit code. Enter it
                  with your new password. {PASSWORD_RULES}
                </p>
                <form action={completeReset} style={{ marginTop: 14 }}>
                  <label>
                    Code
                    <input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 \-]{6,9}" maxLength={9} required autoFocus />
                  </label>
                  <label style={{ marginTop: 10 }}>
                    New password
                    <input name="newPassword" type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                  </label>
                  <label style={{ marginTop: 10 }}>
                    Confirm new password
                    <input name="confirmPassword" type="password" autoComplete="new-password" minLength={8} maxLength={256} required />
                  </label>
                  <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                    Change password <Icon name="arrow" size={17} />
                  </button>
                </form>
                <Link className="auth-back" href="/login?step=reset">← Ask for a new code</Link>
              </>
            ) : (
              <>
                <form action={signInWithPassword} style={{ marginTop: 14 }}>
                  <label>
                    Email
                    <input name="email" type="email" autoComplete="username" maxLength={128} required autoFocus />
                  </label>
                  <label style={{ marginTop: 10 }}>
                    Password
                    <input name="password" type="password" autoComplete="current-password" maxLength={256} required />
                  </label>
                  <button type="submit" className="button-primary" style={{ marginTop: 14 }}>
                    Sign in <Icon name="arrow" size={17} />
                  </button>
                </form>
                <Link className="auth-back" href="/login?step=reset">Forgot your password?</Link>
              </>
            )}
            <div className="auth-notice">
              <p><strong>Looking for your race photos?</strong>Runners do not need a staff account. Participant galleries open in a later release.</p>
            </div>
            <Link className="auth-back" href="/">← Back to events</Link>
          </div>
        </div>
      </main>
      <PublicFooter />
    </>
  );
}
