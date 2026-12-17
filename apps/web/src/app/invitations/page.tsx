import Link from "next/link";
import { Brand } from "../../components/Brand.tsx";
import type { SearchParams } from "../../components/Flash.tsx";
import { QuietFooter } from "../../components/PublicChrome.tsx";
import SignOutForm from "../../components/SignOutForm.tsx";
import { ROLE_GIVES, acceptButtonClass, organizationInitials } from "../../lib/invitation-page.ts";
import { loadInvitations } from "../../lib/invitations.ts";
import { readFlash } from "../../lib/notices.ts";
import { roleLabel } from "../../lib/roles.ts";
import { canUseDashboard, loadViewer } from "../../lib/viewer.ts";
import { signOut } from "../../server/auth-actions.ts";
import { load, staffClient } from "../../server/staff.ts";
import { acceptInvitation } from "./actions.ts";
import "../login/login.css";
import "./invitations.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Organization invitations · Fotosho", robots: { index: false } };

function PhotoCredit() {
  return (
    <>
      Photograph, cropped and tinted:{" "}
      <a href="https://commons.wikimedia.org/wiki/File:Chicago_2005_marathon_start.jpg">Chicago 2005 marathon start</a> by Richard Smith{" "}
      (<a href="https://creativecommons.org/licenses/by/2.0/">CC BY 2.0</a>), via Wikimedia Commons.
    </>
  );
}

/**
 * P6-038: the round 34 boards (StaffInvitations-dw4l, StaffInvitationsStates-6wzn) on the staff
 * sign-in card (P6-016). Display only: the reads, the accept form (membershipId and
 * invitationRevision), the server action and its redirects are unchanged.
 */
export default async function InvitationsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const client = await staffClient();
  const [viewer, invitations] = await load(Promise.all([loadViewer(client), loadInvitations(client)]));
  const { notice, error } = readFlash(await searchParams);
  return (
    <div className="hm hm-auth-page">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <div className="hm-auth">
        <div className="hm-auth__card">
          <header className="hm-auth__side hm-on-ink">
            <figure className="hm-photo hm-auth__photo">
              <img src="/img/auth/start-line.jpg" srcSet="/img/auth/start-line-800.jpg 800w, /img/auth/start-line.jpg 1600w" sizes="(max-width: 60rem) 100vw, 880px" width={1600} height={1200} alt="Marathon runners filling a city street, seen from above" fetchPriority="high" />
            </figure>
            <div className="hm-auth__bar">
              <Brand />
            </div>
            <div className="hm-auth__intro">
              <p className="hm-auth__slogan">Behind every finish line.</p>
              <p>For event organizers and their photography teams.</p>
            </div>
          </header>
          <main className="hm-auth__main" id="main-content">
            <div className="hm-auth__panel">
              {canUseDashboard(viewer) ? <Link className="hm-link hm-inv-back" href="/dashboard">Back to dashboard</Link> : null}
              <h1>Invitations</h1>
              {notice ? <p className="hm-auth__flash" role="status">{notice}</p> : null}
              {error ? <p className="hm-auth__flash hm-auth__flash--error" role="alert">{error}</p> : null}
              {invitations.length === 0 ? (
                <div className="hm-inv-none">
                  <h2>No invitations waiting</h2>
                  <p>When an organization invites this email address, the invitation appears here.</p>
                </div>
              ) : (
                <>
                  <p className="hm-inv-lede">Accepting an invitation gives you that role’s access in the organization.</p>
                  <ul className="hm-inv-list">
                    {invitations.map((invitation, index) => (
                      <li key={invitation.membershipId} className="hm-inv">
                        <span className="hm-inv__tile" aria-hidden="true">{organizationInitials(invitation.organizationName)}</span>
                        <div className="hm-inv__body">
                          <h2>{invitation.organizationName}</h2>
                          <p>
                            You are invited as <strong>{roleLabel(invitation.role)}</strong>.{" "}
                            <span className="hm-inv__gives">{ROLE_GIVES[invitation.role]}</span>
                          </p>
                        </div>
                        <form className="hm-inv__form" action={acceptInvitation}>
                          <input type="hidden" name="membershipId" value={invitation.membershipId} />
                          <input type="hidden" name="invitationRevision" value={invitation.invitationRevision} />
                          <button type="submit" className={acceptButtonClass(index)}>
                            Accept invitation<span className="visually-hidden">: {invitation.organizationName}</span>
                          </button>
                        </form>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <div className="hm-inv-out">
                <SignOutForm action={signOut} buttonClassName="hm-btn hm-btn--secondary hm-btn--small" />
              </div>
            </div>
          </main>
        </div>
      </div>
      <QuietFooter credits={<PhotoCredit />} />
    </div>
  );
}
