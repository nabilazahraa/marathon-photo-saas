import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { racesSummary } from "../../../../../../../lib/races.ts";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import type { Page, Race } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { createCheckpoint, createRace, updateCheckpoint, updateRace } from "../actions.ts";
import { AddRaceForm, ArchivedRaces, PlusIcon, RaceSection, type RaceActions } from "./RaceBlocks.tsx";
import "./races.css";

const InfoIcon = () => (
  <svg className="hm-races-ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5" /><path d="M10 9v4.5M10 6.5v.01" /></svg>
);
const TickIcon = () => (
  <svg className="hm-races-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3.5 3.5L15 7" /></svg>
);

/**
 * P6-008: races and checkpoints, moved from the overview to their own page. P6-022 rebuilds it
 * from the approved round 18 boards (StaffEventRaces*, docs/design/approved/pages/races*.html):
 * a summary with what is not filled in yet, one block per active race with its course drawn to
 * scale over the checkpoint table, archived races folded into one list, and Add a race last.
 * Same read, same role gate, same server actions and form fields.
 */
export default async function RacesPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId);
  const races = await load(client.get<Page<Race>>(`/v1/organizer/events/${event.id}/races`));
  const canManage = roleAllows(org.role, "manage");
  const active = races.items.filter((race) => race.status === "active");
  const archived = races.items.filter((race) => race.status !== "active");
  const summary = racesSummary(races.items);
  const actions: RaceActions = { updateRace, createCheckpoint, updateCheckpoint };
  // Every render after a save or a refused change remounts the blocks, so open edit forms close
  // and show the stored values again.
  const rendered = Date.now().toString(36);
  const scope = { organizationId: org.id, eventId: event.id, canManage };

  return (
    <div className="hm hm-races">
      <div className="hm-races-head">
        <p className="hm-races-head__lede">
          A race is a distance runners enter, such as a 10K. Checkpoints are the places along it where photos are taken.
        </p>
        {canManage ? (
          <a className="hm-btn hm-btn--secondary hm-btn--small" href="#add-race">
            <PlusIcon className="hm-races-ico" />Add a race
          </a>
        ) : null}
      </div>

      <Flash params={await searchParams} />

      {races.items.length === 0 ? (
        <p className="hm-races-none">{canManage ? "No races yet. Add the first one below." : "No races yet."}</p>
      ) : (
        <section className="hm-races-sum" aria-label="Summary">
          <dl>
            <div><dt>Races</dt><dd>{summary.races}</dd></div>
            <div><dt>Active checkpoints</dt><dd>{summary.activeCheckpoints}</dd></div>
            <div><dt>Archived races</dt><dd>{summary.archivedRaces}</dd></div>
          </dl>
          {summary.fixes.length > 0 ? (
            <div className="hm-races-fixes">
              <p className="hm-races-fixes__title">Not filled in yet</p>
              <ul>
                {summary.fixes.map((fix) => (
                  <li key={`${fix.raceId}-${fix.action}`}>
                    <InfoIcon />
                    <span>{fix.text}</span>
                    {canManage ? (
                      <a className="hm-link" href={`#race-${fix.raceId}`}>
                        {fix.action}<span className="visually-hidden">: {fix.text}</span>
                      </a>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : summary.races > 0 ? (
            <div className="hm-races-fixes hm-races-fixes--clear">
              <ul><li><TickIcon /><span>Every active race has a distance and checkpoints.</span></li></ul>
            </div>
          ) : null}
        </section>
      )}

      {active.map((race, index) => (
        <RaceSection key={`${race.id}-${rendered}`} race={race} position={index + 1} actions={actions} {...scope} />
      ))}

      {archived.length > 0 ? (
        <ArchivedRaces key={`archived-${rendered}`} races={archived} firstPosition={active.length + 1} actions={actions} {...scope} />
      ) : null}

      {canManage ? (
        <AddRaceForm
          key={`add-${rendered}`}
          organizationId={org.id}
          eventId={event.id}
          codes={races.items.map((race) => race.code)}
          action={createRace}
        />
      ) : null}
    </div>
  );
}
