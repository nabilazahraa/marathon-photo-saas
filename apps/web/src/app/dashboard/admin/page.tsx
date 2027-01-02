import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../components/Flash.tsx";
import { LandHere } from "../../../components/LandHere.tsx";
import { formatDate } from "../../../components/format.ts";
import { first, type AdminOverview } from "../../../lib/admin-overview.ts";
import { ownerInvite, owedSummary, transitions, waitingForApproval } from "../../../lib/admin-portal.ts";
import type { AdminOrganization, Page } from "../../../lib/types.ts";
import { load, requireViewer } from "../../../server/staff.ts";
import { PHOTO_EMAIL_LIMIT_MAX, type PhotoEmailSettings } from "../../../lib/photo-emails.ts";
import { changeOrganizationStatus, createOrganization, inviteOwner, setPhotoEmailLimit } from "./actions.ts";
import { AdminHead, AdminSection, Counts, MoneySection, StatusTag } from "./AdminParts.tsx";

/**
 * P6-040 (round 35): the platform admin overview. What needs the admin first, then the money by
 * currency, the organizations in their own scroll pane, and the platform's counts beside the
 * New organization form (the page's one lime button). The fee-contract forms are gone: fotosho
 * takes 20% of each sale (owner decision, 17 December 2026); the API's fee-contract routes stay.
 */
export default async function AdminPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const q = first(params.q).trim().slice(0, 100);
  const orgs = await load(client.get<Page<AdminOrganization>>("/v1/admin/organizations"));
  const overview = await load(client.get<AdminOverview>("/v1/admin/overview"));
  // An extra: without it the page still opens, and its panel says so.
  const photoEmails = await client.get<PhotoEmailSettings>("/v1/admin/photo-emails").catch(() => null);
  const shown = orgs.items.filter((org) => !q || `${org.name} ${org.slug}`.toLowerCase().includes(q.toLowerCase()));
  const owed = owedSummary(overview.money);
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Platform admin"
        lede="Every organization on fotosho, what needs you, and the money by currency." />
      <Flash params={params} />

      <section aria-labelledby="hm-ad-needs">
        <h2 id="hm-ad-needs" className="visually-hidden">What needs you</h2>
        <ul className="hm-ad-stand">
          <li className="is-key">
            <span className="hm-ad-stand__n">{waitingForApproval(orgs.items).toLocaleString("en-GB")}</span>
            <span className="hm-ad-stand__what">Waiting for approval</span>
            <span className="hm-ad-stand__then">New organizations start as pending</span>
            <a className="hm-link" href="#hm-ad-orgs">See them</a>
          </li>
          <li>
            <span className="hm-ad-stand__n">{overview.failedJobs.toLocaleString("en-GB")}</span>
            <span className="hm-ad-stand__what">Failed processing / validation</span>
            <span className="hm-ad-stand__then">Processing and validation jobs; neither has a safe retry</span>
            <Link className="hm-link" href="/dashboard/admin/jobs">Failed jobs</Link>
          </li>
          <li>
            <span className="hm-ad-stand__n">{owed.lead}</span>
            <span className="hm-ad-stand__what">Owed to organizers</span>
            <span className="hm-ad-stand__then">After refunds and payouts{owed.more ? `; and ${owed.more}` : ""}</span>
            <Link className="hm-link" href="/dashboard/admin/payouts">Organizer payouts</Link>
          </li>
          <li>
            <span className="hm-ad-stand__n">{overview.liveEvents.toLocaleString("en-GB")}</span>
            <span className="hm-ad-stand__what">Live events</span>
            <span className="hm-ad-stand__then">Runners can find their photos now</span>
            <Link className="hm-link" href="/dashboard/admin/events?status=published">All events</Link>
          </li>
        </ul>
      </section>

      <MoneySection data={overview} id="hm-ad-money" />

      <AdminSection id="hm-ad-orgs" title="Organizations"
        note="Approve a pending one, then invite its owner. The invitation waits until they sign in and accept it."
        tools={
          <form method="get" className="hm-ad-find">
            <label className="hm-ad-field hm-ad-field--find"><span>Search organizations</span>
              <input type="search" name="q" maxLength={100} defaultValue={q} /></label>
            <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Search</button>
            <Link className="hm-link" href="/dashboard/admin">Clear</Link>
            <a className="hm-btn hm-btn--secondary hm-btn--small" href="#hm-ad-new">New organization</a>
          </form>
        }>
        {shown.length ? (
          <div className="hm-ad-pane hm-ad-pane--org" tabIndex={0} role="region" aria-label="Organizations, scrolls">
            <table className="hm-ad-tbl hm-ad-tbl--org">
              <caption className="visually-hidden">Organizations</caption>
              <thead>
                <tr><th scope="col">Name and slug</th><th scope="col">Status</th><th scope="col">Created</th>
                  <th scope="col">Status change</th><th scope="col">Owner</th></tr>
              </thead>
              <tbody>
                {shown.map((org) => {
                  const invite = ownerInvite(org.status);
                  return (
                    <tr key={org.id}>
                      <td>
                        <Link className="hm-link" href={`/dashboard/admin/organizations/${org.id}`}>{org.name}</Link>
                        <span className="hm-ad-meta">{org.slug}</span>
                        <span className="hm-ad-meta hm-ad-id">{org.id}</span>
                      </td>
                      <td><StatusTag status={org.status} /></td>
                      <td className="hm-ad-nowrap">{formatDate(org.createdAt, "UTC")}</td>
                      <td>
                        <div className="hm-ad-acts">
                          {transitions(org.status).map((t) => (
                            <form key={t.status} action={changeOrganizationStatus}>
                              <input type="hidden" name="organizationId" value={org.id} />
                              <input type="hidden" name="status" value={t.status} />
                              <button type="submit" className={`hm-btn hm-btn--small ${t.ink ? "hm-ad-ink" : "hm-btn--secondary"}`}>{t.label}</button>
                            </form>
                          ))}
                        </div>
                      </td>
                      <td>
                        {invite.kind === "form" ? (
                          <form className="hm-ad-inv" action={inviteOwner}>
                            <input type="hidden" name="organizationId" value={org.id} />
                            <input type="email" name="email" required maxLength={320} placeholder="Owner email" aria-label={`Owner email for ${org.name}`} />
                            <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Invite owner</button>
                          </form>
                        ) : <span className="hm-ad-meta">{invite.text}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : <p className="hm-ad-empty">{q ? "No organizations match that search." : "No organizations yet."}</p>}
      </AdminSection>

      <div className="hm-ad-rv">
        <div className="hm-ad-rv__main">
          <AdminSection id="hm-ad-platform" title="The platform" note="Counts across every organization, drafts and archived events included.">
            <Counts data={overview} scope="platform" />
          </AdminSection>
        </div>
        <div className="hm-ad-rv__side">
          <section className="hm-ad-side" id="hm-ad-new" aria-labelledby="hm-ad-new-t">
            <h2 id="hm-ad-new-t">New organization</h2>
            <form className="hm-ad-form" action={createOrganization}>
              <label className="hm-ad-field"><span>Name</span><input name="name" required maxLength={200} /></label>
              <label className="hm-ad-field"><span>Slug</span>
                <input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" aria-describedby="hm-ad-slug-hint" />
                <span className="hm-ad-hint" id="hm-ad-slug-hint">Lowercase letters, digits and single hyphens.</span>
              </label>
              <div><button type="submit" className="hm-btn hm-btn--primary">Create as pending</button></div>
            </form>
            <p className="hm-ad-side__foot">Then approve it in the list and invite its owner by email.</p>
          </section>
          <section className="hm-ad-side" id="hm-ad-mail" aria-labelledby="hm-ad-mail-t">
            <LandHere id="hm-ad-mail" />
            <h2 id="hm-ad-mail-t">Photo emails</h2>
            {photoEmails === null ? <p>Not loaded. Reload to try again.</p> : (
              <>
                <p>
                  {photoEmails.dailyLimit === 0
                    ? <><strong>Off.</strong> Organizers can’t email runners that their photos are ready.</>
                    : <><strong>On.</strong> {photoEmails.usedToday.toLocaleString("en-GB")} of {photoEmails.dailyLimit.toLocaleString("en-GB")} used today, for all organizers together. An email that couldn’t be sent counts too.</>}
                </p>
                <form className="hm-ad-form" action={setPhotoEmailLimit}>
                  <label className="hm-ad-field"><span>Most emails a day</span>
                    <input name="dailyLimit" type="number" required min={0} max={PHOTO_EMAIL_LIMIT_MAX} step={1} defaultValue={photoEmails.dailyLimit} aria-describedby="hm-ad-mail-hint" />
                    <span className="hm-ad-hint" id="hm-ad-mail-hint">0 switches them off. At most {PHOTO_EMAIL_LIMIT_MAX.toLocaleString("en-GB")}.</span>
                  </label>
                  <div><button type="submit" className="hm-btn hm-btn--secondary">Save</button></div>
                </form>
                <p className="hm-ad-side__foot">Start with a small number. Sign-in codes go out from the same email account, and many wrong addresses can get it blocked.</p>
              </>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}
