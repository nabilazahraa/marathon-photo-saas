import type { ReactNode } from "react";

/** P6-008: page heading for organization-level pages; navigation lives in the sidebar. */
export function OrgHeader({
  org,
  title,
  actions,
}: {
  org: { name: string };
  title: string;
  actions?: ReactNode;
}) {
  return (
    <div className="main-head">
      <div>
        <p className="main-crumb">{org.name}</p>
        <h1>{title}</h1>
      </div>
      {actions ? <div className="actions">{actions}</div> : null}
    </div>
  );
}
