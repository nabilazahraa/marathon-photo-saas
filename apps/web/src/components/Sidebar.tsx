import Link from "next/link";
import type { ReactNode } from "react";
import { roleLabel, type MembershipRole, type NavGroup } from "../lib/roles.ts";
import type { Viewer } from "../lib/viewer.ts";
import { signOut } from "../server/auth-actions.ts";
import { Brand } from "./Brand.tsx";
import { NavLink } from "./NavLink.tsx";
import SignOutForm from "./SignOutForm.tsx";

function initials(name: string): string {
  const [first = "?", second] = name.trim().split(/\s+/).filter(Boolean);
  return (second ? first.charAt(0) + second.charAt(0) : first.slice(0, 2)).toUpperCase();
}

/**
 * P6-008: the organizer sidebar shell. `top` is the workspace switcher or the event card;
 * the groups come from the role-aware navigation in lib/roles.ts.
 */
export function Sidebar({ label, top, groups }: { label: string; top: ReactNode; groups: NavGroup[] }) {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand href="/dashboard" /></div>
      {top}
      <nav aria-label={label} className="sidebar-nav">
        {groups.map((group, index) => (
          <div className="sidebar-group" key={group.label ?? `group-${index}`}>
            {group.label ? <p className="sidebar-group-label">{group.label}</p> : null}
            <ul>
              {group.items.map((item, itemIndex) => (
                <li key={item.href}>
                  {/* The first entry is the section root (Events, Overview): exact match only. */}
                  <NavLink href={item.href} exact={index === 0 && itemIndex === 0} also={item.also}>
                    {item.label}
                    {item.waiting ? <span className="sidebar-count">{item.waiting}<span className="visually-hidden"> waiting</span></span> : null}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="sidebar-foot">
        <span>Signed in</span>
        <SignOutForm action={signOut} />
      </div>
    </aside>
  );
}

/** The workspace card: current organization and role, with the other workspaces folded in. */
export function WorkspaceSwitcher({
  viewer,
  current,
}: {
  viewer: Viewer;
  current: { id: string; name: string; role: MembershipRole };
}) {
  const others = viewer.organizations.filter((org) => org.id !== current.id);
  const extra = others.length > 0 || viewer.platformAdmin;
  const card = (
    <>
      <span className="workspace-initials" aria-hidden="true">{initials(current.name)}</span>
      <span className="workspace-copy">
        <strong>{current.name}</strong>
        <span>{roleLabel(current.role)}{extra ? " · switch workspace" : ""}</span>
      </span>
    </>
  );
  return (
    <details className="workspace-switcher">
      <summary>{card}</summary>
      <ul>
        {others.map((org) => (
          <li key={org.id}>
            <Link href={`/dashboard/o/${org.id}`}>
              {org.name} <span className="badge">{roleLabel(org.role)}</span>
            </Link>
          </li>
        ))}
        {viewer.platformAdmin ? <li><Link href="/dashboard/admin">Platform admin</Link></li> : null}
        <li><Link href="/invitations">Invitations</Link></li>
      </ul>
    </details>
  );
}
