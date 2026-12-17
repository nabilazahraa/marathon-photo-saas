import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { Flash, type SearchParams } from "../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../components/format.ts";
import { parseUuid } from "../../../lib/ids.ts";
import { loadFeeContract } from "../../../lib/fee-contract.ts";
import type { ApiClient } from "../../../lib/api-client.ts";
import type { AdminOrganization, Page } from "../../../lib/types.ts";
import { load, requireViewer } from "../../../server/staff.ts";
import { changeOrganizationStatus, createOrganization, inviteOwner, saveFeeContract } from "./actions.ts";
import { FeeContractDetails, FeeContractLoading } from "./FeeContractDetails.tsx";
import { Overview } from "./Overview.tsx";
import { first, type AdminOverview } from "../../../lib/admin-overview.ts";

async function SavedFeeContract({ client, params }: { client: ApiClient; params: SearchParams }) {
  const state = await load(loadFeeContract(client, true, params.organizationId, params.eventId));
  return <FeeContractDetails state={state} />;
}

const TRANSITIONS: Record<string, { status: string; label: string }[]> = {
  pending: [{ status: "active", label: "Approve" }, { status: "closed", label: "Close" }],
  active: [{ status: "suspended", label: "Suspend" }, { status: "closed", label: "Close" }],
  suspended: [{ status: "active", label: "Reactivate" }, { status: "closed", label: "Close" }],
  closed: [],
};

export default async function AdminPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const q = first(params.q).trim().slice(0, 100);
  const orgs = await load(client.get<Page<AdminOrganization>>("/v1/admin/organizations"));
  const overview = await load(client.get<AdminOverview>("/v1/admin/overview"));
  const organizationId = parseUuid(params.organizationId);
  const eventId = parseUuid(params.eventId);
  return (
    <main id="main-content">
      <div className="page-head">
        <h1>Platform admin</h1>
        <Link className="button button-outline" href="/dashboard/admin/jobs">Failed jobs</Link>
        <Link className="button button-outline" href="/dashboard/admin/payouts">Organizer payouts</Link>
      </div>
      <Flash params={params} />
      <Overview data={overview} />
      <p><Link className="button" href="/dashboard/admin/events">Browse all events</Link></p>

      <h2>Organizations</h2>
      <form method="get" className="admin-filters">
        <label>Search organizations<input type="search" name="q" maxLength={100} defaultValue={q}/></label>
        <button type="submit">Search</button><Link href="/dashboard/admin">Clear</Link>
      </form>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Name</th><th>Slug</th><th>Status</th><th>Created</th><th>Actions</th></tr>
          </thead>
          <tbody>
            {orgs.items.filter(org => !q || `${org.name} ${org.slug}`.toLowerCase().includes(q.toLowerCase())).map((org) => (
              <tr key={org.id}>
                <td><Link href={`/dashboard/admin/organizations/${org.id}`}>{org.name}</Link><br /><small className="muted">{org.id}</small></td>
                <td>{org.slug}</td>
                <td><span className={`badge ${statusTone(org.status)}`}>{statusLabel(org.status)}</span></td>
                <td>{org.createdAt.slice(0, 10)}</td>
                <td>
                  {(TRANSITIONS[org.status] ?? []).map((t) => (
                    <form key={t.status} className="inline" action={changeOrganizationStatus}>
                      <input type="hidden" name="organizationId" value={org.id} />
                      <input type="hidden" name="status" value={t.status} />
                      <button type="submit" className={t.status === "active" ? "" : "secondary"}>{t.label}</button>
                    </form>
                  ))}
                  {org.status !== "closed" ? (
                    <form className="inline" action={inviteOwner} style={{ marginTop: 6 }}>
                      <input type="hidden" name="organizationId" value={org.id} />
                      <input type="email" name="email" required maxLength={320} placeholder="Owner email" aria-label="Owner email" />
                      <button type="submit" className="secondary">Invite owner</button>
                    </form>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>New organization</h2>
      <form className="stack" action={createOrganization}>
        <label>Name<input name="name" required maxLength={200} /></label>
        <label>Slug<input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>
        <button type="submit">Create as pending</button>
      </form>

      <h2>Saved fee contract</h2>
      <form className="stack" action="/dashboard/admin" method="get">
        <label>
          Organization
          <select name="organizationId" required defaultValue={organizationId ?? undefined}>
            {orgs.items.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
          </select>
        </label>
        <label>Event id<input name="eventId" required pattern="[0-9a-fA-F-]{36}" defaultValue={eventId ?? ""} /></label>
        <button type="submit">View saved contract</button>
      </form>
      <Suspense key={`${organizationId}:${eventId}`} fallback={<FeeContractLoading />}>
        <SavedFeeContract client={client} params={params} />
      </Suspense>

      <h2>Fee contract (draft)</h2>
      <p className="muted">
        Creates or updates the draft fee contract for one event. Admins have no cross-tenant
        event lookup, so enter the event id; the database checks that it belongs to the
        organization. Amounts are in minor units.
      </p>
      <form className="stack" action={saveFeeContract}>
        <label>
          Organization
          <select name="organizationId" required>
            {orgs.items.map((org) => (
              <option key={org.id} value={org.id}>{org.name}</option>
            ))}
          </select>
        </label>
        <label>Event id<input name="eventId" required pattern="[0-9a-fA-F-]{36}" /></label>
        <label>Participant tier limit<input name="participantTierLimit" type="number" min={1} required /></label>
        <label>Registered participants<input name="registeredParticipantCount" type="number" min={0} required /></label>
        <label>Fixed fee (minor units)<input name="fixedFeeMinor" type="number" min={0} required /></label>
        <label>Included unique photos<input name="includedUniquePhotoCount" type="number" min={0} required /></label>
        <label>Per extra photo (minor units)<input name="perExtraPhotoMinor" type="number" min={0} required /></label>
        <label>Currency<input name="currency" required maxLength={3} pattern="[A-Za-z]{3}" /></label>
        <button type="submit">Save draft</button>
      </form>
    </main>
  );
}
