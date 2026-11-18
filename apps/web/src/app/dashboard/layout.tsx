import Link from "next/link";
import type { ReactNode } from "react";
import { roleLabel } from "../../lib/roles.ts";
import { signOut } from "../../server/auth-actions.ts";
import { requireViewer } from "../../server/staff.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Dashboard · Marathon Photo", robots: { index: false } };

export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const { viewer } = await requireViewer();
  return (
    <>
      <header className="topbar">
        <Link className="brand" href="/dashboard">Marathon Photo</Link>
        <nav aria-label="Workspaces" style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
          {viewer.organizations.map((org) => (
            <Link key={org.id} href={`/dashboard/o/${org.id}`}>
              {org.name} <span className="badge">{roleLabel(org.role)}</span>
            </Link>
          ))}
          {viewer.platformAdmin ? <Link href="/dashboard/admin">Platform admin</Link> : null}
          <Link href="/invitations">Invitations</Link>
        </nav>
        <span className="spacer" />
        <form action={signOut}>
          <button type="submit" className="secondary">Sign out</button>
        </form>
      </header>
      {children}
    </>
  );
}
