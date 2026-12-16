import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import ConfirmButton from "../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { ApiError } from "../../../../../../lib/api-client.ts";
import {
  formatMoneyShort,
  pipelineSegments,
  setupChecklist,
} from "../../../../../../lib/organizer-dashboard.ts";
import type { PipelineProgress } from "../../../../../../lib/photo-library.ts";
import { roleAllows } from "../../../../../../lib/roles.ts";
import type { Page, Price, Race, StaffAssignment, Usage } from "../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../server/staff.ts";
import { changeEventStatus } from "./actions.ts";
import "./overview.css";

interface Transition {
  status: string;
  label: string;
  confirm?: string;
}

const NEXT_STATUS: Record<string, Transition[]> = {
  draft: [{ status: "published", label: "Publish event" }],
  published: [
    { status: "draft", label: "Unpublish", confirm: "Unpublish this event? It will disappear from the public event directory until you publish it again." },
    { status: "archived", label: "Archive", confirm: "Archive this event? It will be removed from the public event directory." },
  ],
};

const STATUS_NOTE: Record<string, string> = {
  draft: "This event is a private draft. Publishing lists it in the public event directory; a start time is required first.",
  published: "This event is live in the public event directory.",
  archived: "This event is archived and no longer listed publicly.",
};

interface SalesTotals {
  totals: Array<{ currency: string; netMinor: string }>;
}

interface FaceSettings {
  searchEnabled: boolean;
}

/**
 * Overview figures are extras: one that is busy or refused shows as "Not loaded" instead of
 * failing the page. An expired session still goes to sign-in.
 */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

const count = (value: number | null | undefined) => (value === null || value === undefined ? "—" : value.toLocaleString("en-GB"));

export default async function EventOverview({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId);
  const api = `/v1/organizer/events/${event.id}`;
  const can = {
    manage: roleAllows(org.role, "manage"),
    review: roleAllows(org.role, "review"),
    billing: roleAllows(org.role, "billing"),
    staff: roleAllows(org.role, "staff"),
    roster: roleAllows(org.role, "roster"),
    upload: roleAllows(org.role, "upload"),
  };
  const skip = Promise.resolve(null);
  const [races, progress, usage, sales, prices, staff, face] = await Promise.all([
    load(client.get<Page<Race>>(`${api}/races`)),
    can.review ? optional(client.get<PipelineProgress>(`${api}/pipeline-progress`)) : skip,
    can.billing ? optional(client.get<Usage>(`${api}/usage`)) : skip,
    can.billing ? optional(client.get<SalesTotals>(`${api}/orders`)) : skip,
    can.billing && can.manage ? optional(client.get<Page<Price>>(`${api}/pricing`)) : skip,
    can.staff ? optional(client.get<Page<StaffAssignment>>(`${api}/staff`)) : skip,
    can.manage ? optional(client.get<FaceSettings>(`${api}/face-settings`)) : skip,
  ]);
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const transitions = can.manage ? (NEXT_STATUS[event.status] ?? []) : [];
  const activeRaces = races.items.filter((race) => race.status === "active");
  // One line per currency (round 15c), never joined into one string.
  const netSales = sales
    ? sales.totals.length === 0
      ? ["None yet"]
      : sales.totals.map((total) => formatMoneyShort(total.netMinor, total.currency))
    : null;
  const steps =
    can.manage && event.status === "draft"
      ? setupChecklist({
          event,
          activeRaces: activeRaces.length,
          checkpoints: activeRaces.reduce(
            (sum, race) => sum + race.checkpoints.filter((cp) => cp.status === "active").length,
            0,
          ),
          rosterHasRunners: can.roster && usage ? usage.registeredParticipantCount > 0 : null,
          photographers: staff
            ? staff.items.filter((a) => a.eventRole === "photographer" && a.status === "active").length
            : null,
          prices: prices ? prices.items.length : null,
        })
      : [];
  const done = steps.filter((step) => step.done).length;
  const segments = progress ? pipelineSegments(progress) : [];
  // Nothing has ever been uploaded: a sentence instead of an empty bar (round 15b). Photos that
  // are processed but not yet published count as uploads, so they never read as "No photos yet".
  const noPhotos =
    progress !== null &&
    progress.uploadAttemptCount <= 0 &&
    progress.acceptedPhotoCount <= 0 &&
    segments.every((segment) => segment.count <= 0) &&
    progress.duplicateCount <= 0 &&
    progress.rejectedCount <= 0;
  // Photos whose processing failed; failed uploads and validation are in the pipeline bar only.
  const failed = progress?.processingFailedCount ?? 0;
  const attention: { tone: "warn" | "off"; text: string; href: string; action: string }[] = [];
  if (failed > 0) {
    attention.push({ tone: "warn", text: `${count(failed)} photos failed processing`, href: `${base}/photos`, action: "Open the photo library" });
  }
  if (face && !face.searchEnabled) {
    attention.push({ tone: "off", text: "Face search is off", href: `${base}/face-search`, action: "Record the attestation to turn it on" });
  }
  // A figure is a number, lines of text (net sales), or null when it could not be loaded.
  const figure = (value: number | null | undefined) => (value === null || value === undefined ? null : value);
  const tiles: { label: string; value: number | string[] | null; href?: string; action?: string }[] = [];
  if (can.review) {
    tiles.push({ label: "Photos published", value: figure(progress?.publishedCount), href: `${base}/photos`, action: "Photo library" });
    // No "matches to review" count: the match list is a locking staff transaction and also
    // returns decided and face matches. That figure waits for the planned summary endpoint.
    tiles.push({ label: "Photos processing", value: figure(progress?.processingCount), href: `${base}/photos`, action: "Photo library" });
  }
  if (can.billing) {
    tiles.push({
      label: "Runners on roster",
      value: figure(usage?.registeredParticipantCount),
      ...(can.roster ? { href: `${base}/roster`, action: "Roster" } : {}),
    });
    tiles.push({ label: "Net sales", value: netSales, href: `${base}/sales`, action: "Sales and refunds" });
  }
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );

  const needsDate = (t: Transition) => t.status === "published" && !event.startsAt;

  return (
    <div className="hm hm-ov">
      <div className="hm-ov__head">
        <p className="hm-ov__status">{STATUS_NOTE[event.status] ?? ""}</p>
        {event.status === "published" || transitions.length > 0 ? (
          <div className="hm-ov__acts">
            {event.status === "published" ? (
              <Link className="hm-btn hm-btn--secondary hm-btn--small hm-ov__btn" href={`/events/${event.id}`}>
                <svg className="hm-ov-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M8 5H5v10h10v-3M11 4h5v5M16 4l-7 7" /></svg>
                View runner page<span className="visually-hidden">, opens the public event page</span>
              </Link>
            ) : null}
            {transitions.map((t) => (
              <form key={t.status} action={changeEventStatus}>
                {ids}
                <input type="hidden" name="status" value={t.status} />
                {t.confirm ? (
                  <ConfirmButton confirm={t.confirm} className="hm-ov__plain">{t.label}</ConfirmButton>
                ) : (
                  <button
                    type="submit"
                    className="hm-btn hm-btn--primary hm-btn--small hm-ov__btn"
                    disabled={needsDate(t)}
                    title={event.startsAt ? undefined : "Set a start date first"}
                    aria-describedby={needsDate(t) ? "publish-why" : undefined}
                  >
                    {t.label}
                  </button>
                )}
              </form>
            ))}
            {transitions.some(needsDate) ? (
              <p className="hm-ov__why" id="publish-why">
                Set a start date first. <Link className="hm-link" href={`${base}/details`}>Add it in Details</Link>
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
      <Flash params={await searchParams} />

      {steps.length > 0 ? (
        <section className="hm-ov-sec" aria-labelledby="checklist-title">
          <div className="hm-ov-sec__head">
            <div>
              <h2 id="checklist-title">Get ready for race day</h2>
              <p className="hm-ov-sec__aside">{done} of {steps.length} done.</p>
            </div>
            <span className="hm-ov-meter" role="img" aria-label={`${done} of ${steps.length} steps done`}>
              {steps.map((step, index) => <span key={step.key} className={index < done ? "on" : undefined} />)}
            </span>
          </div>
          <ol className="hm-ov-todo">
            {steps.map((step, index) => (
              <li key={step.key} className={step.done ? "hm-ov-todo__item hm-ov-todo__item--done" : "hm-ov-todo__item"}>
                <span className="hm-ov-todo__mark" aria-hidden="true">
                  {step.done ? <svg className="hm-ov-ico" viewBox="0 0 20 20"><path d="m5 10 3.5 3.5L15 7" /></svg> : index + 1}
                </span>
                <strong>{step.title}{step.done ? <span className="visually-hidden"> (done)</span> : null}</strong>
                <span>{step.detail}</span>
                <Link className="hm-link" href={`${base}/${step.path}`}>{step.action}</Link>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {tiles.length > 0 ? (
        <dl className="hm-ov-stats">
          {tiles.map((tile) => (
            <div key={tile.label}>
              <dt>{tile.label}</dt>
              {tile.value === null ? (
                <>
                  <dd className="hm-ov-stats__fig hm-ov-stats__fig--text">Not loaded</dd>
                  <dd className="hm-ov-stats__note">Reload to try again</dd>
                </>
              ) : (
                <>
                  {typeof tile.value === "number" ? (
                    <dd className="hm-ov-stats__fig">{count(tile.value)}</dd>
                  ) : (
                    <dd className="hm-ov-stats__fig hm-ov-stats__fig--text">
                      {tile.value.map((line) => <span key={line}>{line}</span>)}
                    </dd>
                  )}
                  {tile.href ? (
                    <dd className="hm-ov-stats__note">
                      <Link className="hm-link" href={tile.href}>{tile.action}<span className="visually-hidden">, {tile.label.toLowerCase()}</span></Link>
                    </dd>
                  ) : null}
                </>
              )}
            </div>
          ))}
        </dl>
      ) : null}

      {can.upload && !can.review ? (
        <section className="hm-ov-sec hm-ov-callout" aria-labelledby="upload-title">
          <div>
            <h2 id="upload-title">Upload photos</h2>
            <p>Add your photos for this event. They are checked and processed before anyone sees them.</p>
          </div>
          <Link className="hm-btn hm-btn--primary hm-btn--small hm-ov__btn" href={`${base}/upload`}>Open upload</Link>
        </section>
      ) : null}

      {progress || attention.length > 0 ? (
        <div className="hm-ov-pair">
          {progress ? (
            <section className="hm-ov-sec" aria-labelledby="pipeline-title">
              <div className="hm-ov-sec__head">
                <h2 id="pipeline-title">Photo pipeline</h2>
                <span className="hm-ov-sec__aside">Updates when you reload</span>
              </div>
              {noPhotos ? (
                <p>No photos yet. Photographers upload from Upload once the event has them assigned.</p>
              ) : (
                <>
                  <div className="hm-ov-lane" aria-hidden="true">
                    {segments.map((segment) =>
                      segment.percent > 0 ? <span key={segment.key} className={`hm-ov-k--${segment.key}`} style={{ width: `${segment.percent}%` }} /> : null,
                    )}
                  </div>
                  <dl className="hm-ov-legend">
                    {segments.map((segment) => (
                      <div key={segment.key}>
                        <dt><span className={`hm-ov-k--${segment.key}`} aria-hidden="true" />{segment.label}</dt>
                        <dd>{count(segment.count)}</dd>
                      </div>
                    ))}
                  </dl>
                  <p className="hm-ov-also">
                    Also: {count(progress.duplicateCount)} duplicates skipped, {count(progress.rejectedCount)} rejected.{" "}
                    <Link className="hm-link" href={`${base}/photos`}>Open photo library</Link>
                  </p>
                </>
              )}
            </section>
          ) : null}
          <section className="hm-ov-sec" aria-labelledby="attention-title">
            <div className="hm-ov-sec__head">
              <h2 id="attention-title">Needs attention</h2>
            </div>
            {attention.length === 0 ? (
              <p>Nothing needs you right now.</p>
            ) : (
              <ul className="hm-ov-attn">
                {attention.map((item) => (
                  <li key={item.text} className={item.tone}>
                    <strong>{item.text}</strong>
                    <Link className="hm-link" href={item.href}>{item.action}</Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}

      <section className="hm-ov-sec" aria-labelledby="races-title">
        <div className="hm-ov-sec__head">
          <h2 id="races-title">Races and checkpoints</h2>
          {can.manage ? <Link className="hm-link" href={`${base}/races`}>Edit races</Link> : null}
        </div>
        {activeRaces.length === 0 ? (
          <p>
            No races yet.{can.manage ? <> <Link className="hm-link" href={`${base}/races`}>Add the first race</Link>.</> : null}
          </p>
        ) : (
          <ul className="hm-ov-races">
            {activeRaces.map((race) => {
              const checkpoints = race.checkpoints.filter((cp) => cp.status === "active");
              return (
                <li key={race.id} className="hm-ov-race">
                  <span className="hm-ov-race__name">
                    <strong>{race.name}</strong>
                    <span>{race.distanceM === null ? "Distance not set" : `${race.distanceM.toLocaleString("en-GB")} m`}</span>
                  </span>
                  {checkpoints.length === 0 ? (
                    <div className="hm-ov-track hm-ov-track--none"><p>No checkpoints yet</p></div>
                  ) : (
                    <ol className="hm-ov-track" aria-label="Checkpoints, in course order">
                      {checkpoints.map((cp) => <li key={cp.id}>{cp.name}</li>)}
                    </ol>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
