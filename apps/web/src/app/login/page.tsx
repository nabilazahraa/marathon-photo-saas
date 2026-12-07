import Link from "next/link";
import { redirect } from "next/navigation";
import { Flash, type SearchParams } from "../../components/Flash.tsx";
import { Icon } from "../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { getAuthAdapter } from "../../lib/auth/adapter.ts";
import { signIn } from "../../server/auth-actions.ts";
import { currentSession } from "../../server/session.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Staff sign-in · Marathon Photo" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  if (await currentSession()) redirect("/dashboard");
  const params = await searchParams;
  const available = getAuthAdapter() !== null;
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
            <h2>Staff sign-in</h2>
            <Flash params={params} />
            {available ? (
              <>
                <p>You will be taken to the secure sign-in page, then brought back to your workspace.</p>
                <form action={signIn} style={{ marginTop: 14 }}>
                  <button type="submit" className="button-primary">Continue to sign-in <Icon name="arrow" size={17} /></button>
                </form>
              </>
            ) : (
              <div className="auth-notice">
                <p><strong>Sign-in is unavailable</strong>Ask the operator to check the authentication configuration.</p>
              </div>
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
