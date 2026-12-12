import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import ConfirmButton from "../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { ApiError } from "../../../../../../lib/api-client.ts";
import {
  formatMoneyShort,
  pipelineSegments,
  pendingReviewCount,
  setupChecklist,
} from "../../../../../../lib/organizer-dashboard.ts";
import { matchesPath, type MatchPage, type PipelineProgress } from "../../../../../../lib/photo-library.ts";
import { roleAllows } from "../../../../../../lib/roles.ts";
import type { Page, Price, Race, StaffAssignment, Usage } from "../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../server/staff.ts";
import { changeEventStatus } from "./actions.ts";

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
 * Overview figures are extras: one that is busy or refused shows as "—" instead of failing
 * the page. An expired session still goes to sign-in.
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
  const [races, progress, matches, usage, sales, prices, staff, face] = await Promise.all([
    load(client.get<Page<Race>>(`${api}/races`)),
    can.review ? optional(client.get<PipelineProgress>(`${api}/pipeline-progress`)) : skip,
    can.review ? optional(client.get<MatchPage>(matchesPath(event.id), { limit: 100 })) : skip,
    can.billing ? optional(client.get<Usage>(`${api}/usage`)) : skip,
    can.billing ? optional(client.get<SalesTotals>(`${api}/orders`)) : skip,
    can.billing && can.manage ? optional(client.get<Page<Price>>(`${api}/pricing`)) : skip,
    can.staff ? optional(client.get<Page<StaffAssignment>>(`${api}/staff`)) : skip,
    can.manage ? optional(client.get<FaceSettings>(`${api}/face-settings`)) : skip,
  ]);
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const transitions = can.manage ? (NEXT_STATUS[event.status] ?? []) : [];
  const activeRaces = races.items.filter((race) => race.status === "active");
  const review = matches ? pendingReviewCount(matches.items, matches.nextCursor !== null) : null;
  const reviewCount = review?.label ?? null;
  const netSales = sales
    ? sales.totals.length === 0
      ? "None yet"
      : sales.totals.map((total) => formatMoneyShort(total.netMinor, total.currency)).join(" · ")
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
  const failed = progress?.failedCount ?? 0;
  const attention: { tone: "warn" | "off"; text: string; href: string; action: string }[] = [];
  if (review && (review.pending > 0 || matches?.nextCursor)) {
    attention.push({ tone: "warn", text: `${reviewCount} matches waiting for review`, href: `${base}/review`, action: "Start reviewing" });
  }
  if (failed > 0) {
    attention.push({ tone: "warn", text: `${count(failed)} photos failed processing`, href: `${base}/photos`, action: "Open the photo library" });
  }
  if (face && !face.searchEnabled) {
    attention.push({ tone: "off", text: "Face search is off", href: `${base}/face-search`, action: "Record the attestation to turn it on" });
  }
  const tiles: { label: string; value: string; href?: string; action?: string }[] = [];
  if (can.review) {
    tiles.push({ label: "Photos published", value: count(progress?.publishedCount), href: `${base}/photos`, action: "Photo library" });
    tiles.push({ label: "Matches to review", value: reviewCount ?? "—", href: `${base}/review`, action: "Start reviewing" });
  }
  if (can.billing) {
    tiles.push({
      label: "Runners on roster",
      value: count(usage?.registeredParticipantCount),
      ...(can.roster ? { href: `${base}/roster`, action: "Roster" } : {}),
    });
    tiles.push({ label: "Net sales", value: netSales ?? "—", href: `${base}/sales`, action: "Sales and refunds" });
  }
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );

  return (
    <>
      <div className="page-actions">
        {event.status === "published" ? (
          <Link className="button button-outline" href={`/events/${event.id}`}>View runner page ↗</Link>
        ) : null}
        {transitions.map((t) => (
          <form key={t.status} action={changeEventStatus}>
            {ids}
            <input type="hidden" name="status" value={t.status} />
            {t.confirm ? (
              <ConfirmButton confirm={t.confirm} className="secondary">{t.label}</ConfirmButton>
            ) : (
              <button type="submit" disabled={t.status === "published" && !event.startsAt} title={event.startsAt ? undefined : "Set a start date first"}>
                {t.label}
              </button>
            )}
          </form>
        ))}
      </div>
      <Flash params={await searchParams} />

      {steps.length > 0 ? (
        <section className="card checklist" aria-labelledby="checklist-title">
          <div className="checklist-head">
            <div>
              <h2 id="checklist-title" className="card-title">Get ready for race day</h2>
              <p className="muted">{done} of {steps.length} done. {STATUS_NOTE.draft}</p>
            </div>
            <span className="meter" role="img" aria-label={`${done} of ${steps.length} steps done`}>
              <span style={{ width: `${Math.round((done / steps.length) * 100)}%` }} />
            </span>
          </div>
          <ol className="checklist-grid">
            {steps.map((step, index) => (
              <li key={step.key} className={step.done ? "done" : undefined}>
                <span className="step-mark" aria-hidden="true">{step.done ? "✓" : index + 1}</span>
                <span className="step-copy">
                  <strong>{step.title}{step.done ? <span className="visually-hidden"> (done)</span> : null}</strong>
                  <span>{step.detail}</span>
                </span>
                <Link href={`${base}/${step.path}`}>{step.action} →</Link>
              </li>
            ))}
          </ol>
        </section>
      ) : (
        <p className="status-note">{STATUS_NOTE[event.status] ?? ""}</p>
      )}

      {tiles.length > 0 ? (
        <ul className="tiles">
          {tiles.map((tile) => (
            <li key={tile.label}>
              <span className="tile-label">{tile.label}</span>
              <strong className="tile-value">{tile.value}</strong>
              {tile.href ? <Link href={tile.href}>{tile.action}</Link> : null}
            </li>
          ))}
        </ul>
      ) : null}

      {can.upload && !can.review ? (
        <section className="card upload-callout">
          <div>
            <h2 className="card-title">Upload photos</h2>
            <p className="muted">Add your photos for this event. They are checked and processed before anyone sees them.</p>
          </div>
          <Link className="button" href={`${base}/upload`}>Open upload</Link>
        </section>
      ) : null}

      {progress || attention.length > 0 ? (
        <div className="overview-row">
          {progress ? (
            <section className="card" aria-labelledby="pipeline-title">
              <div className="card-head">
                <h2 id="pipeline-title" className="card-title">Photo pipeline</h2>
                <span className="muted small">Updates when you reload</span>
              </div>
              <div className="pipeline-bar" aria-hidden="true">
                {segments.map((segment) =>
                  segment.percent > 0 ? <span key={segment.key} className={`seg-${segment.key}`} style={{ width: `${segment.percent}%` }} /> : null,
                )}
              </div>
              <ul className="pipeline-legend">
                {segments.map((segment) => (
                  <li key={segment.key} className={`seg-${segment.key}`}>
                    <span>{segment.label}</span>
                    <strong>{count(segment.count)}</strong>
                  </li>
                ))}
              </ul>
              <p className="muted small" style={{ margin: 0 }}>
                Also: {count(progress.duplicateCount)} duplicates skipped, {count(progress.rejectedCount)} rejected.{" "}
                <Link href={`${base}/photos`}>Open photo library</Link>
              </p>
            </section>
          ) : null}
          <section className="card" aria-labelledby="attention-title">
            <h2 id="attention-title" className="card-title">Needs attention</h2>
            {attention.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>Nothing needs you right now.</p>
            ) : (
              <ul className="attention">
                {attention.map((item) => (
                  <li key={item.text} className={item.tone}>
                    <strong>{item.text}</strong>
                    <Link href={item.href}>{item.action}</Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}

      <section className="card" aria-labelledby="races-title">
        <div className="card-head">
          <h2 id="races-title" className="card-title">Races and checkpoints</h2>
          {can.manage ? <Link href={`${base}/races`}>Edit races</Link> : null}
        </div>
        {activeRaces.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>
            No races yet.{can.manage ? <> <Link href={`${base}/races`}>Add the first race</Link>.</> : null}
          </p>
        ) : (
          <ul className="race-lines">
            {activeRaces.map((race) => {
              const checkpoints = race.checkpoints.filter((cp) => cp.status === "active");
              return (
                <li key={race.id}>
                  <span className="race-name">
                    <strong>{race.name}</strong>
                    <span>{race.distanceM === null ? "Distance not set" : `${race.distanceM.toLocaleString("en-GB")} m`}</span>
                  </span>
                  {checkpoints.length === 0 ? (
                    <span className="muted small">No checkpoints yet</span>
                  ) : (
                    <ol className="race-track">
                      {checkpoints.map((cp) => <li key={cp.id}>{cp.name}</li>)}
                    </ol>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </>
  );
}
