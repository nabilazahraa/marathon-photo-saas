import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import type { ReactNode } from "react";
import { ConfirmDialog } from "../../../../../../../components/ConfirmDialog.tsx";
import type { SearchParams } from "../../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import {
  ABILITY_LABEL,
  ledger,
  optionLabel,
  personValue,
  removeCopy,
  staffFlash,
  staffView,
  type Ability,
  type LedgerRow,
} from "../../../../../../../lib/event-staff.ts";
import type { Member, Page, StaffAssignment } from "../../../../../../../lib/types.ts";
import type { UploadWindow } from "../../../../../../../lib/upload-contract.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { addStaff, removeStaff } from "../actions.ts";
import "./staff.css";

/** The upload window is an extra: when it can't be read, its line is left out. */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

const Icon = ({ children }: { children: ReactNode }) => (
  <svg className="hm-staff-ico" viewBox="0 0 20 20" aria-hidden="true">{children}</svg>
);
const ICONS: Record<Ability | "change", ReactNode> = {
  upload: <Icon><path d="M3 7h3l1.5-2h5L14 7h3v9H3z" /><circle cx="10" cy="11.5" r="2.8" /></Icon>,
  sell: <Icon><path d="M5 3h10v14l-2-1.3-1.5 1.3L10 15.7 8.5 17 7 15.7 5 17z" /><path d="M8 7h4M8 10h4" /></Icon>,
  see: <Icon><path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z" /><circle cx="10" cy="10" r="2.3" /></Icon>,
  change: <Icon><circle cx="7" cy="12" r="3.2" /><path d="m9.3 9.7 6.2-6.2M13 6l2 2M11.5 7.5l1.5 1.5" /></Icon>,
};

/**
 * P6-024, from the approved round 20 boards (StaffEventStaff-9f9j, StaffEventStaffStates-8q4a):
 * who can do what here, worked out from the API's rules (lib/event-staff.ts), then the people
 * on this event with a picker to add more. Owners and admins only, as before.
 */
export default async function EventStaffPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "staff");
  const api = `/v1/organizer/events/${event.id}`;
  const [assignments, members, uploadWindow] = await Promise.all([
    load(client.get<Page<StaffAssignment>>(`${api}/staff`)),
    load(client.get<Page<Member>>(`/v1/organizer/organizations/${org.id}/members`)),
    optional(client.get<UploadWindow>(`${api}/upload-window`)),
  ]);
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const view = staffView(members.items, assignments.items);
  const windowOpen = uploadWindow && uploadWindow.eventId === event.id ? uploadWindow.isOpen === true : null;
  const rows = ledger(view, windowOpen);
  const flash = staffFlash(await searchParams, members.items);
  const photographersToAdd = view.groups.some((group) => group.key === "photographer");
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  const added = view.onEvent.length;

  const line = (row: LedgerRow) => (
    <li key={row.key} className={row.warn ? "is-warn" : undefined}>
      <span className="hm-staff-ledger__n">{row.n}</span>
      <span className="hm-staff-ledger__what">{ICONS[row.key === "change" ? "change" : row.key]}{row.what}</span>
      <span className="hm-staff-ledger__then">
        {row.then}
        {row.window === "open" ? <span className="hm-staff-win">Upload window open: they can upload now</span> : null}
        {row.window === "closed" ? (
          <span className="hm-staff-win hm-staff-win--shut">
            Upload window closed: nobody can upload now, owners and admins included.{" "}
            <Link className="hm-link hm-staff-inlink" href={`${base}/upload`}>Open it on the Upload page</Link>
          </span>
        ) : null}
        {row.sub ? <span className="hm-staff-sub">{row.sub}</span> : null}
      </span>
    </li>
  );

  return (
    <div className="hm hm-staff">
      <div className="hm-staff-head">
        <p className="hm-staff-lede">
          Who can work on this event. Owners and admins always can; photographers and other members need adding here.
        </p>
        <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/o/${org.id}/members`} prefetch={false}>Invite someone<LinkPending /></Link>
      </div>

      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}

      <section className="hm-staff-sec" aria-labelledby="staff-acc-title">
        <div className="hm-staff-sec__head">
          <h2 id="staff-acc-title">Who can do what here</h2>
          <p>Worked out from the people below and your owners and admins</p>
        </div>
        <ul className="hm-staff-ledger" aria-label="Who can do what on this event">{rows.map(line)}</ul>
      </section>

      <section className="hm-staff-sec" aria-labelledby="staff-on-title">
        <div className="hm-staff-sec__head">
          <h2 id="staff-on-title">On this event</h2>
          <p>{added === 1 ? "1 person added" : `${added} people added`}</p>
        </div>

        {added === 0 ? (
          <div className="hm-staff-empty">
            <h3>Nobody is on this event yet</h3>
            <p>
              Only owners and admins can work on it.
              {view.picker === "pick"
                ? photographersToAdd
                  ? " Add photographers from the list below so they can upload on race day."
                  : " Add people from the list below."
                : ""}
            </p>
          </div>
        ) : null}

        {view.picker === "pick" ? (
          <form className="hm-staff-add" action={addStaff}>
            {ids}
            <label className="hm-staff-field">
              <span>Add someone to this event</span>
              <select name="person" required defaultValue="">
                <option value="">Choose a person</option>
                {view.groups.map((group) => (
                  <optgroup key={group.key} label={group.label}>
                    {group.people.map((candidate) => (
                      <option key={candidate.membershipId} value={personValue(candidate)}>{optionLabel(candidate)}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Add to event</button>
            <p className="hm-staff-hint">
              Active and invited members of your organization who are not on this event. Invited people get access once they accept.
            </p>
          </form>
        ) : view.picker === "none" ? (
          <div className="hm-state">
            <h3>No one to add yet</h3>
            <p>Invite photographers or other staff to your organization first. They can be added here as soon as you invite them.</p>
            <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/o/${org.id}/members`} prefetch={false}>Invite someone<LinkPending /></Link>
          </div>
        ) : (
          <div className="hm-state">
            <h3>Everyone is on this event</h3>
            <p>Everyone in your organization is on this event. Invite someone new to add more.</p>
          </div>
        )}

        {added > 0 ? (
          <div className="hm-staff-wrap">
            <table className="hm-staff-tbl">
              <caption className="visually-hidden">People added to this event</caption>
              <thead>
                <tr>
                  <th scope="col">Person</th>
                  <th scope="col">Organization role</th>
                  <th scope="col">What they can do here</th>
                  <th scope="col"><span className="visually-hidden">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {view.onEvent.map((person) => {
                  const copy = removeCopy(person);
                  return (
                    <tr key={person.membershipId} className={person.membershipId === flash.added ? "is-new" : undefined}>
                      <td>
                        <span className="hm-staff-who">
                          <span className="hm-staff-who__name">{person.name}</span>
                          {person.email ? <span className="hm-staff-who__mail">{person.email}</span> : null}
                          {person.invited ? <span className="hm-staff-who__mail">Invitation not accepted: access starts when they accept</span> : null}
                        </span>
                      </td>
                      <td>{person.roleLabel}</td>
                      <td>
                        <ul className="hm-staff-can">
                          {person.abilities.map((ability) => <li key={ability}>{ICONS[ability]}{ABILITY_LABEL[ability]}</li>)}
                        </ul>
                      </td>
                      <td>
                        <form action={removeStaff}>
                          {ids}
                          <input type="hidden" name="membershipId" value={person.membershipId} />
                          <input type="hidden" name="eventRole" value={person.eventRole} />
                          <ConfirmDialog
                            label="Remove"
                            hiddenLabel={` ${person.name} from this event`}
                            confirmLabel="Remove from event"
                            title={copy.title}
                            body={copy.body}
                            points={copy.points}
                            className="hm-staff-plain"
                          />
                        </form>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </div>
  );
}
