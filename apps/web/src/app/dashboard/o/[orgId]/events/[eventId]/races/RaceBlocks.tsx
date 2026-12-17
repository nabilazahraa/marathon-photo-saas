"use client";

import { useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ConfirmDialog } from "../../../../../../../components/ConfirmDialog.tsx";
import { courseOf } from "../../../../../../../lib/event-overview.ts";
import {
  CODE_PATTERN,
  SORT_MAX,
  SORT_MIN,
  checkpointRows,
  codeProblem,
  metresReadback,
  raceFacts,
  type CheckpointRow,
} from "../../../../../../../lib/races.ts";
import type { Race } from "../../../../../../../lib/types.ts";

/**
 * P6-022: the round 18 race blocks (StaffEventRaces*, StaffEventRacesEdit*). Rows and races open
 * to edit in place with Save and Cancel; distances are typed in metres with a km read-back. The
 * server actions (../actions.ts) still validate everything and the API authorizes it.
 */

type FormAction = (form: FormData) => Promise<void>;

export interface RaceActions {
  updateRace: FormAction;
  createCheckpoint: FormAction;
  updateCheckpoint: FormAction;
}

interface Scope {
  organizationId: string;
  eventId: string;
  canManage: boolean;
}

const Icon = ({ children, className = "hm-races-ico" }: { children: ReactNode; className?: string }) => (
  <svg className={className} viewBox="0 0 20 20" aria-hidden="true">{children}</svg>
);
export const PlusIcon = ({ className }: { className?: string }) => <Icon className={className}><path d="M10 4v12M4 10h12" /></Icon>;
const MinusIcon = ({ className }: { className?: string }) => <Icon className={className}><path d="M4 10h12" /></Icon>;
const AlertIcon = () => <Icon><path d="M10 3 2.5 16.5h15z" /><path d="M10 8v4M10 14.5v.01" /></Icon>;
export const LockIcon = () => <Icon><rect x="4.5" y="9" width="11" height="8" rx="1.5" /><path d="M7 9V6.5a3 3 0 0 1 6 0V9" /></Icon>;

function Ids({ scope }: { scope: Scope }) {
  return (
    <>
      <input type="hidden" name="organizationId" value={scope.organizationId} />
      <input type="hidden" name="eventId" value={scope.eventId} />
    </>
  );
}

/** A distance typed in metres, with its km read-back (or a hint while it is empty). */
export function MetresField({
  label,
  name,
  min,
  defaultValue = "",
  placeholder,
  suffix = "",
  empty,
  required = false,
}: {
  label: string;
  name: string;
  min: number;
  defaultValue?: string;
  placeholder?: string;
  suffix?: string;
  empty?: string;
  required?: boolean;
}) {
  const id = useId();
  const [value, setValue] = useState(defaultValue);
  const readback = metresReadback(value);
  const note = readback ? `${readback}${suffix}` : (empty ?? null);
  return (
    <div className="hm-races-field hm-races-field--n">
      <label htmlFor={`${id}-m`}>{label}</label>
      <input
        id={`${id}-m`}
        name={name}
        type="number"
        inputMode="numeric"
        min={min}
        max={1_000_000}
        step={1}
        required={required}
        defaultValue={defaultValue}
        placeholder={placeholder}
        aria-describedby={note ? `${id}-km` : undefined}
        onChange={(event) => setValue(event.currentTarget.value)}
      />
      {note ? (
        <span className={readback ? "hm-races-readout" : "hm-races-hint"} id={`${id}-km`}>{note}</span>
      ) : null}
    </div>
  );
}

function SortField({ defaultValue, hint }: { defaultValue: number; hint?: string }) {
  const id = useId();
  return (
    <div className="hm-races-field hm-races-field--xs">
      <label htmlFor={`${id}-s`}>Sort number</label>
      <input
        id={`${id}-s`}
        name="sortOrder"
        type="number"
        inputMode="numeric"
        required
        min={SORT_MIN}
        max={SORT_MAX}
        step={1}
        defaultValue={defaultValue}
        aria-describedby={hint ? `${id}-h` : undefined}
      />
      {hint ? <span className="hm-races-hint" id={`${id}-h`}>{hint}</span> : null}
    </div>
  );
}

function StatusField({ defaultValue, hint, onChange }: { defaultValue: string; hint?: string; onChange?: (status: string) => void }) {
  const id = useId();
  return (
    <div className="hm-races-field hm-races-field--n">
      <label htmlFor={`${id}-st`}>Status</label>
      <select
        id={`${id}-st`}
        name="status"
        defaultValue={defaultValue}
        aria-describedby={hint ? `${id}-h` : undefined}
        onChange={(event) => onChange?.(event.currentTarget.value)}
      >
        <option value="active">Active</option>
        <option value="archived">Archived</option>
      </select>
      {hint ? <span className="hm-races-hint" id={`${id}-h`}>{hint}</span> : null}
    </div>
  );
}

/** Puts focus back on the button that opened a form once the form closes. */
function useReturnFocus() {
  const opener = useRef<HTMLButtonElement>(null);
  const back = () => requestAnimationFrame(() => opener.current?.focus());
  return { opener, back };
}

function CheckpointLine({
  row,
  columns,
  scope,
  action,
}: {
  row: CheckpointRow;
  columns: number;
  scope: Scope;
  action: FormAction;
}) {
  const [editing, setEditing] = useState(false);
  const { opener, back } = useReturnFocus();
  if (editing) {
    return (
      <tr className="is-editing">
        <td colSpan={columns}>
          <form className="hm-races-frow hm-races-frow--row" action={action} aria-label={`Edit checkpoint ${row.name}`}>
            <Ids scope={scope} />
            <input type="hidden" name="checkpointId" value={row.id} />
            <label className="hm-races-field hm-races-field--wide">
              <span>Checkpoint name</span>
              <input name="name" required maxLength={120} defaultValue={row.name} autoFocus />
            </label>
            <MetresField
              label="Distance (m)"
              name="distanceM"
              min={0}
              defaultValue={row.distanceM === null ? "" : String(row.distanceM)}
              placeholder="Optional"
              suffix=" from the start"
            />
            <SortField defaultValue={row.sortOrder} />
            <StatusField defaultValue={row.status === "archived" ? "archived" : "active"} />
            <span className="hm-races-acts">
              <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">
                Save<span className="visually-hidden"> {row.name}</span>
              </button>
              <button type="button" className="hm-races-plain" onClick={() => { setEditing(false); back(); }}>
                Cancel
              </button>
            </span>
          </form>
        </td>
      </tr>
    );
  }
  return (
    <tr className={row.archived ? "is-archived" : undefined}>
      <td className="hm-races-cps__n">{row.position}</td>
      <td className="hm-races-cps__name">
        <span className="hm-races-cpname">{row.name}</span>
        {row.archived ? <span className="hm-races-tag">Archived</span> : null}
      </td>
      <td className="hm-races-num" data-label="At">{row.at}</td>
      <td className="hm-races-num" data-label={row.gap === "" ? undefined : "Gap"}>
        {row.gap === "" ? null : row.warn ? (
          <span className="hm-races-warn"><AlertIcon />{row.gap}</span>
        ) : (
          <span className="hm-races-gap">{row.gap}</span>
        )}
      </td>
      {scope.canManage ? (
        <td className="hm-races-cps__act">
          <button ref={opener} type="button" className="hm-races-plain hm-races-plain--row" onClick={() => setEditing(true)}>
            Edit<span className="visually-hidden"> {row.name}</span>
          </button>
        </td>
      ) : null}
    </tr>
  );
}

function RaceEditForm({
  race,
  scope,
  action,
  onCancel,
}: {
  race: Race;
  scope: Scope;
  action: FormAction;
  onCancel: () => void;
}) {
  const id = useId();
  const [status, setStatus] = useState(race.status === "archived" ? "archived" : "active");
  const archiving = race.status === "active" && status === "archived";
  return (
    <form className="hm-races-editrace" action={action} aria-labelledby={`${id}-t`}>
      <Ids scope={scope} />
      <input type="hidden" name="raceId" value={race.id} />
      <div className="hm-races-editrace__top">
        <h3 id={`${id}-t`}>Edit {race.name}</h3>
        <span className="hm-races-editrace__fixed">
          <LockIcon />Code <span className="hm-races-code">{race.code}</span> is fixed: the roster uses it
        </span>
      </div>
      <div className="hm-races-frow">
        <label className="hm-races-field hm-races-field--wide">
          <span>Race name</span>
          <input name="name" required maxLength={120} defaultValue={race.name} autoFocus />
        </label>
        <MetresField
          label="Distance (m)"
          name="distanceM"
          min={1}
          defaultValue={race.distanceM === null ? "" : String(race.distanceM)}
          placeholder="Optional"
        />
        <SortField defaultValue={race.sortOrder} hint="Lower first" />
        <StatusField
          defaultValue={race.status === "archived" ? "archived" : "active"}
          hint="Archived: no new checkpoints, and roster rows with its code are refused"
          onChange={setStatus}
        />
      </div>
      <span className="hm-races-acts">
        {archiving ? (
          <ConfirmDialog
            label="Save race"
            title={`Archive ${race.name}?`}
            body={`It takes no new checkpoints, and a roster import refuses rows with code ${race.code}. You can set it back to Active later.`}
            className="hm-btn hm-btn--secondary hm-btn--small"
          />
        ) : (
          <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Save race</button>
        )}
        <button type="button" className="hm-races-plain" onClick={onCancel}>Cancel</button>
      </span>
    </form>
  );
}

function AddCheckpoint({ race, scope, action }: { race: Race; scope: Scope; action: FormAction }) {
  return (
    <details className="hm-races-addcp">
      <summary>
        <PlusIcon className="hm-races-ico hm-races-addcp__closed" />
        <MinusIcon className="hm-races-ico hm-races-addcp__open" />
        Add a checkpoint<span className="visually-hidden"> to {race.name}</span>
      </summary>
      <form className="hm-races-frow hm-races-frow--add" action={action}>
        <Ids scope={scope} />
        <input type="hidden" name="raceId" value={race.id} />
        <label className="hm-races-field hm-races-field--wide">
          <span>Checkpoint name</span>
          <input name="name" required maxLength={120} placeholder="Finish line" />
        </label>
        <MetresField label="Distance (m)" name="distanceM" min={0} placeholder="Optional" suffix=" from the start" />
        <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Add checkpoint</button>
      </form>
      <p className="hm-races-hint hm-races-addcp__hint">Added at the end of the list. Change its sort number to move it.</p>
    </details>
  );
}

/** One race: its head, the course drawn to scale, the checkpoint table and adding a checkpoint. */
export function RaceSection({
  race,
  position,
  organizationId,
  eventId,
  canManage,
  actions,
  heading = "h2",
  startEditing = false,
}: {
  race: Race;
  position: number;
  organizationId: string;
  eventId: string;
  canManage: boolean;
  actions: RaceActions;
  heading?: "h2" | "h3";
  startEditing?: boolean;
}) {
  const scope: Scope = { organizationId, eventId, canManage };
  const [editing, setEditing] = useState(canManage && startEditing);
  const { opener, back } = useReturnFocus();
  const archived = race.status !== "active";
  const facts = raceFacts(race);
  const course = courseOf(race);
  const rows = checkpointRows(race);
  const columns = canManage ? 5 : 4;
  const Heading = heading;
  const titleId = `race-${race.id}-title`;
  const scaleClass = [
    "hm-races-scale",
    course.even ? "hm-races-scale--even" : "",
    course.stagger ? "hm-races-scale--stagger" : "",
    course.marks.length === 1 ? "hm-races-scale--one" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <section className={archived ? "hm-races-race hm-races-race--archived" : "hm-races-race"} id={`race-${race.id}`} aria-labelledby={titleId}>
      <div className="hm-races-race__head">
        <span className="hm-races-race__pos" aria-hidden="true">{position}</span>
        <div className="hm-races-race__title">
          <Heading id={titleId}>{race.name}</Heading>
          <dl className="hm-races-meta">
            <div><dt>Code</dt><dd><span className="hm-races-code">{race.code}</span></dd></div>
            <div><dt>Distance</dt><dd>{facts.distance}</dd></div>
            <div><dt>Checkpoints</dt><dd>{facts.checkpoints}</dd></div>
          </dl>
        </div>
        {archived || (canManage && !editing) ? (
          <div className="hm-races-race__acts">
            {archived ? <span className="hm-races-tag">Archived</span> : null}
            {canManage && !editing ? (
              <button ref={opener} type="button" className="hm-races-plain" onClick={() => setEditing(true)}>
                Edit race<span className="visually-hidden"> {race.name}</span>
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      {editing ? (
        <RaceEditForm race={race} scope={scope} action={actions.updateRace} onCancel={() => { setEditing(false); back(); }} />
      ) : null}

      {course.marks.length > 0 ? (
        <div className="hm-races-track">
          <ol className={scaleClass} aria-label={`Checkpoints along the ${race.name} course`}>
            {course.marks.map((mark) => (
              <li key={mark.id} style={{ "--at": `${mark.at}%` } as CSSProperties}>
                <span>
                  <span className="hm-races-scale__n" title={mark.name}>{mark.name}</span>
                  {mark.km ? <small>{mark.km}</small> : null}
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : (
        <p className="hm-races-none">
          {race.checkpoints.length > 0
            ? "Every checkpoint is archived."
            : canManage && !archived
              ? "No checkpoints yet. Add the places along the course where photos are taken."
              : "No checkpoints yet."}
        </p>
      )}

      {rows.length > 0 ? (
        <table className="hm-races-cps">
          <caption className="visually-hidden">Checkpoints of the {race.name}, in order</caption>
          <thead>
            <tr>
              <th scope="col" className="hm-races-cps__n">Order</th>
              <th scope="col" className="hm-races-cps__name">Checkpoint</th>
              <th scope="col" className="hm-races-num hm-races-cps__at">At</th>
              <th scope="col" className="hm-races-num hm-races-cps__gap">Gap</th>
              {canManage ? <th scope="col" className="hm-races-cps__act"><span className="visually-hidden">Actions</span></th> : null}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <CheckpointLine key={row.id} row={row} columns={columns} scope={scope} action={actions.updateCheckpoint} />
            ))}
          </tbody>
        </table>
      ) : null}

      {canManage ? (
        archived ? (
          <p className="hm-races-addcp__none">
            Archived races take no new checkpoints, and a roster import refuses rows with code {race.code}. Set the race to Active to change that.
          </p>
        ) : (
          <AddCheckpoint race={race} scope={scope} action={actions.createCheckpoint} />
        )
      ) : null}
    </section>
  );
}

/** Archived races fold into one list; a manager opens one to edit it or set it back to Active. */
export function ArchivedRaces({
  races,
  firstPosition,
  organizationId,
  eventId,
  canManage,
  actions,
}: {
  races: Race[];
  firstPosition: number;
  organizationId: string;
  eventId: string;
  canManage: boolean;
  actions: RaceActions;
}) {
  return (
    <section className="hm-races-arch" aria-labelledby="archived-races-title">
      <h2 id="archived-races-title">Archived races</h2>
      <ul>
        {races.map((race, index) => (
          <ArchivedRace
            key={race.id}
            race={race}
            position={firstPosition + index}
            organizationId={organizationId}
            eventId={eventId}
            canManage={canManage}
            actions={actions}
          />
        ))}
      </ul>
    </section>
  );
}

function ArchivedRace({
  race,
  position,
  organizationId,
  eventId,
  canManage,
  actions,
}: {
  race: Race;
  position: number;
  organizationId: string;
  eventId: string;
  canManage: boolean;
  actions: RaceActions;
}) {
  const [open, setOpen] = useState(false);
  const panel = `archived-${race.id}`;
  return (
    <li>
      <div className="hm-races-arch__row">
        <span className="hm-races-arch__name"><strong>{race.name}</strong><span className="hm-races-code">{race.code}</span></span>
        <span className="hm-races-arch__sum">{courseOf(race).summary}</span>
        {canManage ? (
          <button
            type="button"
            className="hm-races-plain hm-races-plain--row"
            aria-expanded={open}
            aria-controls={open ? panel : undefined}
            onClick={() => setOpen(!open)}
          >
            {open ? "Close" : "Edit"}<span className="visually-hidden"> {race.name}</span>
          </button>
        ) : null}
      </div>
      {open ? (
        <div id={panel} className="hm-races-arch__open">
          <RaceSection
            race={race}
            position={position}
            organizationId={organizationId}
            eventId={eventId}
            canManage={canManage}
            actions={actions}
            heading="h3"
            startEditing
          />
        </div>
      ) : null}
    </li>
  );
}

/** The short code, checked as it is typed against the codes on the page, in our wording. */
function CodeField({ codes }: { codes: string[] }) {
  const id = useId();
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <div className="hm-races-field">
      <label htmlFor={`${id}-c`}>Short code</label>
      <input
        id={`${id}-c`}
        name="code"
        required
        maxLength={40}
        pattern={CODE_PATTERN}
        placeholder="10k"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-err ${id}-h` : `${id}-h`}
        onChange={(event) => {
          const input = event.currentTarget;
          const next = codeProblem(input.value, codes);
          input.setCustomValidity(next ?? "");
          setProblem(next);
        }}
      />
      <span className="hm-races-hint" id={`${id}-h`}>Lowercase letters, digits and hyphens.</span>
      {problem ? <span className="hm-races-err" id={`${id}-err`}>{problem}</span> : null}
    </div>
  );
}

export function AddRaceForm({
  organizationId,
  eventId,
  codes,
  action,
}: {
  organizationId: string;
  eventId: string;
  codes: string[];
  action: FormAction;
}) {
  return (
    <section className="hm-races-add" id="add-race" aria-labelledby="add-race-title">
      <div className="hm-races-add__why">
        <h2 id="add-race-title">Add a race</h2>
        <p>Add each distance runners can enter. Checkpoints come after, on the race.</p>
      </div>
      <form action={action}>
        <Ids scope={{ organizationId, eventId, canManage: true }} />
        <div className="hm-races-frow">
          <label className="hm-races-field">
            <span>Race name</span>
            <input name="name" required maxLength={120} placeholder="10K" />
          </label>
          <CodeField codes={codes} />
          <MetresField label="Distance (m)" name="distanceM" min={1} placeholder="10000" empty="For example 10000 for a 10K" />
        </div>
        <p className="hm-races-rule">
          <LockIcon />
          <span>The short code cannot be changed later. Your roster CSV uses it: race_category must match the code of an active race, in any case.</span>
        </p>
        <span className="hm-races-acts">
          <button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Add race</button>
        </span>
      </form>
    </section>
  );
}
