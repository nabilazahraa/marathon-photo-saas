import { organizationNav, roleLabel, type MembershipRole } from "../lib/roles.ts";
import { Tabs } from "./Tabs.tsx";

/** Heading and section tabs for organization-level pages (events list, staff). */
export function OrgHeader({ org }: { org: { id: string; name: string; role: MembershipRole } }) {
  const items = organizationNav(org.role, `/dashboard/o/${org.id}`);
  return (
    <>
      <div className="page-head">
        <h1>{org.name} <span className="badge">{roleLabel(org.role)}</span></h1>
      </div>
      {items.length > 1 ? <Tabs label="Organization" items={items} /> : null}
    </>
  );
}
