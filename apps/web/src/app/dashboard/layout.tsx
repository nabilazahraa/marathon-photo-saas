import type { ReactNode } from "react";
import { Brand } from "../../components/Brand.tsx";
import { NavLink } from "../../components/NavLink.tsx";
import SignOutForm from "../../components/SignOutForm.tsx";
import { roleLabel } from "../../lib/roles.ts";
import { signOut } from "../../server/auth-actions.ts";
import { requireViewer } from "../../server/staff.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Dashboard · Marathon Photo", robots: { index: false } };

export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const { viewer } = await requireViewer();
  return (
    <>
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="topbar">
        <Brand href="/dashboard" />
        <nav aria-label="Workspaces" className="workspace-nav">
          {viewer.organizations.map((org) => (
            <NavLink key={org.id} href={`/dashboard/o/${org.id}`}>
              {org.name} <span className="badge">{roleLabel(org.role)}</span>
            </NavLink>
          ))}
          {viewer.platformAdmin ? <NavLink href="/dashboard/admin">Platform admin</NavLink> : null}
          <NavLink href="/invitations">Invitations</NavLink>
        </nav>
        <span className="spacer" />
        <SignOutForm action={signOut} />
      </header>
      {children}
    </>
  );
}
