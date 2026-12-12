import { roleLabel } from "../lib/roles.ts";
import type { Viewer } from "../lib/viewer.ts";
import { signOut } from "../server/auth-actions.ts";
import { Brand } from "./Brand.tsx";
import { NavLink } from "./NavLink.tsx";
import SignOutForm from "./SignOutForm.tsx";

/** Top bar for staff pages outside an organization workspace (platform admin, no workspace yet). */
export function StaffTopbar({ viewer }: { viewer: Viewer }) {
  return (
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
  );
}
