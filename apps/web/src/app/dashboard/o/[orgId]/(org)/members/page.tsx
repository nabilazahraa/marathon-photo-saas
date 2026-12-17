import Link from "next/link";
import type { ReactNode } from "react";
import { ConfirmDialog } from "../../../../../../components/ConfirmDialog.tsx";
import type { SearchParams } from "../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../components/LinkPending.tsx";
import {
  ROLE_COPY,
  afterAccepting,
  canInviteAgain,
  changeConsequence,
  invitePrefill,
  offerFor,
  orgStaffFlash,
  orgStaffView,
  removeCopy,
  removedLine,
  roleRowOrder,
  withdrawCopy,
  worksOn,
  type OrgStaffPerson,
} from "../../../../../../lib/org-staff.ts";
import { invitableRoles, roleLabel, type MembershipRole } from "../../../../../../lib/roles.ts";
import type { Member, Page } from "../../../../../../lib/types.ts";
import { load, requireOrg } from "../../../../../../server/staff.ts";
import { inviteStaff, updateMember } from "../actions.ts";
import { EditCancel, TeamRow, WaitRow } from "./StaffRows.tsx";
import "./members.css";

const Icon = ({ children, className = "hm-os-ico" }: { children: ReactNode; className?: string }) => (
  <svg className={className} viewBox="0 0 20 20" aria-hidden="true" focusable="false">{children}</svg>
);
const PLUS = <Icon><path d="M10 4v12M4 10h12" /></Icon>;
const CHECK = <Icon><path d="m5 10.5 3 3 7-7" /></Icon>;
const INFO = <Icon><circle cx="10" cy="10" r="7" /><path d="M10 9v5M10 6.5v.01" /></Icon>;
const CHEVRON = <Icon className="hm-os-ico hm-os-fold__mark"><path d="m8 5 5 5-5 5" /></Icon>;

/** Role rows: a radio, the role and what it allows. */
function RoleRows({
  roles,
  checked,
  current,
}: {
  roles: readonly MembershipRole[];
  checked: MembershipRole | null;
  /** The person's role now, when it is shown in the list (the role editor). */
  current?: MembershipRole | null;
}) {
  return (
    <div className="hm-os-rrows">
      {current && !roles.includes(current) ? (
        <label className="hm-os-rrow is-off">
          <input type="radio" name="role" value="" disabled />
          <span>
            <strong>{roleLabel(current)}, now</strong>
            <span>No longer offered. Pick another role to change it.</span>
          </span>
        </label>
      ) : null}
      {roleRowOrder(roles).map((role) => (
        <label key={role} className="hm-os-rrow">
          <input type="radio" name="role" value={role} required defaultChecked={role === checked} />
          <span>
            <strong>
              {roleLabel(role)}
              {current === role ? <span className="hm-os-tag">Now</span> : null}
            </strong>
            <span>{ROLE_COPY[role].long}</span>
          </span>
        </label>
      ))}
    </div>
  );
}

/**
 * P6-033, from the approved round 29 boards (StaffOrgTeam-crh2, StaffOrgTeamChange-jnxb,
 * StaffOrgTeamStates-knmd): the counts, the team, the invitations waiting with their path,
 * Invite someone, and the two notes beside them. Owners and admins only, as before; every
 * change offered here is one the API allows for this role (lib/org-staff.ts), and the API
 * rechecks each one.
 */
export default async function MembersPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId, "staff");
  const members = await load(
    client.get<Page<Member>>(`/v1/organizer/organizations/${org.id}/members`),
  );
  const query = await searchParams;
  const view = orgStaffView(members.items);
  const flash = orgStaffFlash(query);
  const roles = invitableRoles(org.role);
  const prefill = invitePrefill(query, view, org.role);
  const base = `/dashboard/o/${org.id}/members`;
  const ids = (target: OrgStaffPerson) => (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="membershipId" value={target.membershipId} />
    </>
  );

  const editor = (target: OrgStaffPerson, offered: readonly MembershipRole[]) => (
    <form className="hm-os-edit" action={updateMember}>
      {ids(target)}
      <fieldset>
        <legend>{target.name}’s role</legend>
        <RoleRows
          roles={offered}
          checked={target.role && offered.includes(target.role) ? target.role : null}
          current={target.role}
        />
      </fieldset>
      <p className="hm-os-pnote">{INFO}<span>{changeConsequence(target)}</span></p>
      <div className="hm-os-edit__acts">
        <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Save role</button>
        <EditCancel />
      </div>
    </form>
  );

  const revoke = (target: OrgStaffPerson, copy: { title: string; body: string; points: string[] }, label: string, confirmLabel: string, hidden: string) => (
    <form action={updateMember}>
      {ids(target)}
      <input type="hidden" name="intent" value="revoke" />
      <ConfirmDialog
        label={label}
        hiddenLabel={hidden}
        confirmLabel={confirmLabel}
        title={copy.title}
        body={copy.body}
        points={copy.points}
        className="hm-os-btn hm-os-btn--danger"
      />
    </form>
  );

  const why = (text: string) => <p className="hm-os-why">{text}</p>;
  const onlyYou = view.counts.active <= 1;

  return (
    <div className="hm hm-os">
      <div className="hm-os-head">
        <div>
          <p className="hm-os-head__crumb">{org.name}</p>
          <h1>Staff and invitations</h1>
        </div>
        <p className="hm-os-head__lede">
          Who can sign in to {org.name}, and what each person can do. Owners and admins work on every event; photographers only on events they’re added to.
        </p>
        {roles.length > 0 ? (
          <a className="hm-os-btn hm-os-head__invite" href="#invite">{PLUS}Invite someone</a>
        ) : null}
      </div>

      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}

      <section aria-labelledby="os-glance">
        <h2 id="os-glance" className="visually-hidden">Your team at a glance</h2>
        <ul className="hm-os-stand">
          <li className="is-key">
            <span className="hm-os-stand__n">{view.counts.active}</span>
            <span className="hm-os-stand__what">Active</span>
            <span className="hm-os-stand__then">Can sign in and work now</span>
          </li>
          <li>
            <span className="hm-os-stand__n">{view.counts.waiting}</span>
            <span className="hm-os-stand__what">Waiting to accept</span>
            <span className="hm-os-stand__then">No access until they accept</span>
          </li>
          <li>
            <span className="hm-os-stand__n">{view.counts.removed}</span>
            <span className="hm-os-stand__what">Removed</span>
            <span className="hm-os-stand__then">Can be invited again</span>
          </li>
        </ul>
      </section>

      <section className="hm-os-sec" aria-labelledby="os-team">
        <div>
          <h2 id="os-team">Team</h2>
          <p className="hm-os-sec__note">
            {view.counts.active} active. Billing and Viewer aren’t offered for new people any more; those who have them keep them.
          </p>
        </div>
        {onlyYou ? (
          <div className="hm-os-note">
            <h3>Only you so far</h3>
            <p>
              {roles.includes("admin")
                ? "Invite photographers so they can upload on race day, or an admin to share the work."
                : "Invite photographers so they can upload on race day."}
            </p>
            {roles.length > 0 ? <p><a className="hm-os-btn" href="#invite">Invite someone</a></p> : null}
          </div>
        ) : null}
        {view.team.length > 0 ? (
          <div className="hm-os-pane" tabIndex={0} role="region" aria-labelledby="os-team">
            <table className="hm-os-tbl">
              <caption className="visually-hidden">Active members of {org.name}</caption>
              <thead>
                <tr>
                  <th scope="col">Person</th>
                  <th scope="col">Role</th>
                  <th scope="col">Works on</th>
                  <th scope="col">Added</th>
                  <th scope="col"><span className="visually-hidden">Changes</span></th>
                </tr>
              </thead>
              <tbody>
                {view.team.map((target) => {
                  const offer = offerFor(org.role, target);
                  const cells = (
                    <>
                      <td>
                        <span className="hm-os-pp">
                          <span className="hm-os-pp__name">
                            {target.name}
                            {target.paused ? <span className="hm-os-tag hm-os-tag--off">No longer offered</span> : null}
                          </span>
                          {target.displayName ? <span className="hm-os-pp__mail">{target.email}</span> : null}
                        </span>
                      </td>
                      <td>
                        <span className="hm-os-tm__role">
                          {target.roleLabel}
                          {target.roleShort ? <span>{target.roleShort}</span> : null}
                        </span>
                      </td>
                      <td>{worksOn(target.role)}</td>
                      <td className="hm-os-tm__added">{target.added}</td>
                    </>
                  );
                  return (
                    <TeamRow
                      key={target.membershipId}
                      name={target.name}
                      cells={cells}
                      why={"why" in offer ? why(offer.why) : null}
                      editor={"roles" in offer && offer.roles.length > 0 ? editor(target, offer.roles) : null}
                      remove={"roles" in offer ? revoke(target, removeCopy(target, org.name), "Remove", "Remove access", ` ${target.name}`) : null}
                    />
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
        {view.removed.length > 0 ? (
          <details className="hm-os-fold">
            <summary>{CHEVRON}Removed ({view.removed.length})</summary>
            <ul className="hm-os-rm">
              {view.removed.map((target) => (
                <li key={target.membershipId}>
                  <span className="hm-os-pp">
                    <span className="hm-os-pp__name">{target.name}</span>
                    {target.displayName ? <span className="hm-os-pp__mail">{target.email}</span> : null}
                  </span>
                  <span className="hm-os-rm__was">{removedLine(target)}</span>
                  {canInviteAgain(org.role, target) ? (
                    <Link className="hm-os-btn" href={`${base}?again=${target.membershipId}#invite`} prefetch={false}>
                      Invite again<span className="visually-hidden">: {target.name}</span>
                      <LinkPending />
                    </Link>
                  ) : null}
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </section>

      <div className="hm-os-rv">
        <div className="hm-os-rv__main">
          <section className="hm-os-sec" aria-labelledby="os-wait">
            <div>
              <h2 id="os-wait">Waiting to accept</h2>
              {view.waiting.length > 0 ? (
                <p className="hm-os-sec__note">
                  {view.waiting.length === 1 ? "1 invitation." : `${view.waiting.length} invitations.`} They can’t see any event until they sign in and accept.
                </p>
              ) : null}
            </div>
            {view.waiting.length === 0 ? (
              <div className="hm-os-note">
                <h3>No invitations waiting</h3>
                <p>Everyone you invited has accepted or been removed.</p>
              </div>
            ) : (
              <ul className="hm-os-wl">
                {view.waiting.map((target) => {
                  const offer = offerFor(org.role, target);
                  const after = afterAccepting(target.role);
                  return (
                    <WaitRow
                      key={target.membershipId}
                      name={target.email}
                      who={
                        <div className="hm-os-wl__who">
                          <span className="hm-os-pp">
                            <span className={target.displayName ? "hm-os-pp__name" : "hm-os-pp__name hm-os-none"}>{target.displayName ?? "No name yet"}</span>
                            <span className="hm-os-pp__mail">{target.email}</span>
                          </span>
                          <span className="hm-os-wl__meta">{target.roleLabel}</span>
                        </div>
                      }
                      path={
                        <ol className="hm-os-path" aria-label={`Where the invitation to ${target.email} stands`}>
                          <li className="hm-os-path__s hm-os-path__s--done">
                            <span className="hm-os-path__m">{CHECK}</span>
                            <span className="hm-os-path__t"><strong>Invited</strong></span>
                          </li>
                          <li className="hm-os-path__s hm-os-path__s--now">
                            <span className="hm-os-path__m">2</span>
                            <span className="hm-os-path__t"><strong>Accepts</strong><span>Under Invitations</span></span>
                          </li>
                          <li className="hm-os-path__s hm-os-path__s--next">
                            <span className="hm-os-path__m">3</span>
                            <span className="hm-os-path__t"><strong>{after.title}</strong><span>{after.note}</span></span>
                          </li>
                        </ol>
                      }
                      why={"why" in offer ? why(offer.why) : null}
                      editor={"roles" in offer && offer.roles.length > 0 ? editor(target, offer.roles) : null}
                      withdraw={"roles" in offer ? revoke(target, withdrawCopy(target), "Withdraw", "Withdraw invitation", ` the invitation to ${target.email}`) : null}
                    />
                  );
                })}
              </ul>
            )}
          </section>

          {roles.length > 0 ? (
            <section className="hm-os-sec" aria-labelledby="os-invite" id="invite">
              <div>
                <h2 id="os-invite">Invite someone</h2>
                <p className="hm-os-sec__note">They sign in with this email address and accept before they get access.</p>
              </div>
              <form className="hm-os-inv" action={inviteStaff}>
                <input type="hidden" name="organizationId" value={org.id} />
                <label className="hm-os-field">
                  Email address
                  <input
                    type="email"
                    name="email"
                    required
                    maxLength={320}
                    autoComplete="off"
                    placeholder="name@example.com"
                    defaultValue={prefill?.email}
                  />
                </label>
                <fieldset>
                  <legend>Role</legend>
                  {roles.includes("owner") ? null : <p className="hm-os-fnote">Only owners can invite owners and admins.</p>}
                  <RoleRows roles={roles} checked={prefill?.role ?? (roles.includes("photographer") ? "photographer" : (roles[0] ?? null))} />
                </fieldset>
                <div>
                  <button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Send invitation</button>
                </div>
              </form>
            </section>
          ) : null}
        </div>

        <aside className="hm-os-rv__side" aria-label="How inviting and changing staff works">
          <section className="hm-os-card" aria-labelledby="os-after">
            <h2 id="os-after">After you invite</h2>
            <ol className="hm-os-steps">
              <li>New to fotosho? They get an email with a temporary password. Already have a sign-in? No email is sent, so tell them yourself.</li>
              <li>They sign in and accept under Invitations. Until then they can’t see anything.</li>
              <li>Photographers: add them to an event on its Staff page.</li>
            </ol>
          </section>
          <section className="hm-os-card" aria-labelledby="os-before">
            <h2 id="os-before">Before you change someone</h2>
            <dl className="hm-os-rules">
              <div>
                <dt>Changing a role or removing someone</dt>
                <dd>Takes them off every event they were added to.</dd>
              </div>
              <div>
                <dt>Your own role</dt>
                <dd>You can’t change it or remove yourself. Ask another owner.</dd>
              </div>
              <div>
                <dt>The last owner</dt>
                <dd>Can’t be removed or given another role. Make someone else an owner first.</dd>
              </div>
              <div>
                <dt>Removed people</dt>
                <dd>Can be invited again. An email that’s already active or invited can’t be.</dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  );
}
