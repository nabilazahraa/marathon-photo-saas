import Link from "next/link";
import { roleLabel } from "../../../lib/roles.ts";
import type { Viewer } from "../../../lib/viewer.ts";

/** The workspace card for the platform admin: the viewer's organizations and Invitations, as the
 * old top bar listed them. The links sit inside the closed <details>, so they prefetch only once
 * the menu is opened. */
export function AdminSwitcher({ viewer }: { viewer: Viewer }) {
  return (
    <details className="workspace-switcher">
      <summary>
        <span className="workspace-initials" aria-hidden="true">PA</span>
        <span className="workspace-copy">
          <strong>Platform admin</strong>
          <span>All organizations · switch workspace</span>
        </span>
      </summary>
      <ul>
        {viewer.organizations.map((org) => (
          <li key={org.id}>
            <Link href={`/dashboard/o/${org.id}`}>
              {org.name} <span className="badge">{roleLabel(org.role)}</span>
            </Link>
          </li>
        ))}
        <li><Link href="/invitations">Invitations</Link></li>
      </ul>
    </details>
  );
}
