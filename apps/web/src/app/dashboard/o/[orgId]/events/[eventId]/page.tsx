import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import { Suspense, type CSSProperties, type ReactNode } from "react";
import { ConfirmDialog } from "../../../../../../components/ConfirmDialog.tsx";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../components/LinkPending.tsx";
import { formatDate, formatDateTime } from "../../../../../../components/format.ts";
import { ApiError } from "../../../../../../lib/api-client.ts";
import { courseOf, daysUntil, journeyStages, photoFunnel } from "../../../../../../lib/event-overview.ts";
import { galleryModeLabel } from "../../../../../../lib/gallery-mode-label.ts";
import { formatMoneyShort, setupChecklist } from "../../../../../../lib/organizer-dashboard.ts";
import type { PipelineProgress } from "../../../../../../lib/photo-library.ts";
import { eventPages, roleAllows } from "../../../../../../lib/roles.ts";
import type { Page, Price, Race, StaffAssignment, Usage } from "../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../server/staff.ts";
import { ReviewNotices } from "../../../../../../components/ReviewNotices.tsx";
import { changeEventStatus } from "./actions.ts";
import { TellRunners, TellRunnersLoading } from "./TellRunners.tsx";
import "./overview.css";

interface Transition {
  status: string;
  label: string;
  confirm?: { title: string; body: string };
}

const NEXT_STATUS: Record<string, Transition[]> = {
  draft: [{ status: "published", label: "Publish event" }],
  published: [
    {
      status: "draft",
      label: "Unpublish",
      confirm: { title: "Unpublish this event?", body: "It will disappear from the public event directory until you publish it again." },
    },
    {
      status: "archived",
      label: "Archive",
      confirm: { title: "Archive this event?", body: "It will be removed from the public event directory." },
    },
  ],
};

const DRAFT_NOTE = "This event is a private draft. Publishing opens its page to anyone who has the link. fotosho checks your first event before it shows on the home page. A start time is required first.";
const ARCHIVED_NOTE = "This event is archived and no longer listed publicly.";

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

const count = (value: number) => Math.max(0, value).toLocaleString("en-GB");
const plural = (value: number, one: string, many: string) => (value === 1 ? one : many);

const Icon = ({ d, children }: { d?: string; children?: ReactNode }) => (
  <svg className="hm-ov-ico" viewBox="0 0 20 20" aria-hidden="true">{d ? <path d={d} /> : children}</svg>
);
const Tick = () => <Icon d="m5 10 3.5 3.5L15 7" />;

/** A panel figure that could not be loaded (round 16c): the page still renders. */
const NotLoaded = () => (
  <div className="hm-ov-lead hm-ov-lead--text"><strong>Not loaded</strong><span>Reload to try again</span></div>
);

/**
 * P6-019, rebuilt for P6-020 from the approved round 16 boards (StaffEventOverview2*): the
 * event head, the journey from set-up to gallery close, what needs you, then one panel per
 * question. Each panel shows only figures this role already loads; nothing new is fetched.
 */
export default async function EventOverview({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, viewer, org, event } = await requireEvent(orgId, eventId);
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
  const orgBase = `/dashboard/o/${org.id}`;
  // A link is shown only when this role has that page in its sidebar.
  const pages = eventPages(org.role, base);
  const href = (path: string) => (pages.has(`${base}/${path}`) ? `${base}/${path}` : null);
  const eventsLabel = org.role === "photographer" ? "Your events" : "Events";
  const transitions = can.manage ? (NEXT_STATUS[event.status] ?? []) : [];
  const needsDate = (t: Transition) => t.status === "published" && !event.startsAt;
  const activeRaces = races.items.filter((race) => race.status === "active");
  const photographers = staff
    ? staff.items.filter((a) => a.eventRole === "photographer" && a.status === "active").length
    : null;
  const steps = can.manage
    ? setupChecklist({
        event,
        activeRaces: activeRaces.length,
        checkpoints: activeRaces.reduce(
          (sum, race) => sum + race.checkpoints.filter((cp) => cp.status === "active").length,
          0,
        ),
        rosterHasRunners: can.roster && usage ? usage.registeredParticipantCount > 0 : null,
        photographers,
        prices: prices ? prices.items.length : null,
      })
    : [];
  const done = steps.filter((step) => step.done).length;
  const now = new Date();
  const journey = journeyStages({
    status: event.status,
    startsAt: event.startsAt,
    publishedAt: event.publishedAt,
    timezoneName: event.timezoneName,
    steps: steps.length > 0 ? { done, total: steps.length } : null,
    now,
    formatDate,
  });
  // "Photos arrive after race day" only while the race date is still ahead.
  const raceDayAhead = event.startsAt !== null && daysUntil(event.startsAt, event.timezoneName, now) > 0;
  const uploadOnly = can.upload && !can.review;

  // Nothing has ever been uploaded: a sentence instead of empty bars (round 16b). Photos that
  // are processed but not yet published count as uploads, so they never read as "No photos yet".
  const noPhotos =
    progress !== null &&
    progress.uploadAttemptCount <= 0 &&
    progress.uploadedCount <= 0 &&
    progress.acceptedPhotoCount <= 0 &&
    progress.publishedCount <= 0 &&
    progress.processingCount <= 0 &&
    progress.validationPendingCount <= 0 &&
    progress.failedCount <= 0 &&
    progress.duplicateCount <= 0 &&
    progress.rejectedCount <= 0;
  const funnel = progress && !noPhotos ? photoFunnel(progress) : null;

  // What needs you: a count, what it is, one action (round 16). The plan allowance card is gone
  // with the 20% fee (owner decision, 17 December 2026).
  const needs: { tone: "bad" | "warn" | "off"; n: string; text: string; href: string | null; action: string }[] = [];
  const failed = progress?.processingFailedCount ?? 0;
  if (failed > 0) {
    needs.push({ tone: "bad", n: count(failed), text: `${plural(failed, "photo", "photos")} failed processing`, href: href("photos"), action: "Open photo library" });
  }
  if (face && !face.searchEnabled) {
    needs.push({ tone: "off", n: "Off", text: "Face search: runners can only find photos by bib", href: href("face-search"), action: "Record the attestation" });
  }
  // A draft being set up shows its checklist instead of what needs you and the small panels,
  // which the checklist already covers (round 16b).
  const settingUp = event.status === "draft" && steps.length > 0;
  // Only reviewers and managers can have a card here (failed photos, face search).
  const showNeeds = !settingUp && (can.review || can.manage);

  // Net sales: one figure, or one line per currency (round 16c), never added together.
  const totals = sales?.totals ?? [];
  const priceOf = (kind: string) => prices?.items.find((price) => price.productKind === kind) ?? null;
  const single = priceOf("single_photo");
  const bundle = priceOf("all_event_photos");

  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );

  const facts: { label: string; icon: ReactNode; value: string }[] = [
    {
      label: "Race day",
      icon: <Icon><rect x="3.5" y="4.5" width="13" height="12" rx="1.5" /><path d="M3.5 8.5h13M7 3v3M13 3v3" /></Icon>,
      value: event.startsAt ? `${formatDateTime(event.startsAt, event.timezoneName)} (${event.timezoneName})` : "Date not set",
    },
    ...(event.locationLabel
      ? [{
          label: "Place",
          icon: <Icon><path d="M10 17s5.5-5 5.5-9a5.5 5.5 0 0 0-11 0c0 4 5.5 9 5.5 9z" /><circle cx="10" cy="8" r="2" /></Icon>,
          value: event.locationLabel,
        }]
      : []),
    {
      label: "Gallery",
      icon: <Icon><rect x="3" y="4" width="14" height="12" rx="1.5" /><path d="m3 13 4-4 4 4 2-2 4 4" /></Icon>,
      value: galleryModeLabel(event.galleryMode),
    },
    {
      label: "Status",
      icon: <Icon><circle cx="10" cy="10" r="6.5" /><path d="M3.5 10h13M10 3.5c2 2 2 11 0 13M10 3.5c-2 2-2 11 0 13" /></Icon>,
      value:
        event.status === "published"
          ? event.publishedAt ? `Live since ${formatDate(event.publishedAt, event.timezoneName)}` : "Live"
          : event.status === "draft" ? "Private draft" : event.status === "archived" ? "Archived" : event.status,
    },
  ];

  // Fotosho's fee (owner decision, 17 December 2026: 20% of what the runner paid, after any
  // coupon; a refund returns its fee). The API still runs the old fee contracts, so the panel
  // states the rule and the real net sales only; no fee or payout amount is worked out here,
  // because how the fee is rounded, and whether Free and Prepaid galleries carry one, are open.
  const sells = event.galleryMode === "paid";
  const fee = can.billing ? (
    <section className="hm-ov-panel" aria-labelledby="fee-title">
      <div className="hm-ov-panel__head">
        <h2 id="fee-title">Fotosho’s fee</h2>
        {href("pricing") ? <Link className="hm-link" href={href("pricing") as string}>Prices</Link> : null}
      </div>
      {!sells ? (
        <>
          {/* Sales from before the gallery stopped selling stay in the Sales panel. */}
          <div className="hm-ov-lead hm-ov-lead--text"><strong>No fee</strong><span>{totals.length === 0 ? "nothing is sold" : "nothing is sold now"}</span></div>
          <p className="hm-ov-quiet">How Free and Prepaid galleries are charged is still to be decided.</p>
        </>
      ) : sales === null ? (
        <NotLoaded />
      ) : (
        <>
          <div className="hm-ov-lead hm-ov-lead--text">
            <strong>20%</strong>
            <span>{totals.length === 0 ? "of each sale, once runners buy" : "of each sale"}</span>
          </div>
          {totals.length === 0 ? (
            <p className="hm-ov-quiet">
              Nothing to pay before runners buy.{event.status === "draft" ? " No charge for uploads, photos or runners." : ""}
            </p>
          ) : (
            <>
              <dl className="hm-ov-kv">
                {totals.map((total) => (
                  <div key={total.currency}>
                    <dt>{totals.length > 1 ? `Net sales, ${total.currency}` : "Net sales"}</dt>
                    <dd>{formatMoneyShort(total.netMinor, total.currency)}</dd>
                  </div>
                ))}
                <div><dt>Coupons</dt><dd>Fee on the price paid</dd></div>
                <div><dt>Refunds</dt><dd>Return their fee</dd></div>
              </dl>
              <p className="hm-ov-quiet">No charge for uploads, photos or runners.</p>
            </>
          )}
        </>
      )}
    </section>
  ) : null;

  const photos = can.review ? (
    <section className="hm-ov-panel" aria-labelledby="photos-title">
      <div className="hm-ov-panel__head">
        <h2 id="photos-title">Photos</h2>
        {noPhotos && href("upload") ? (
          <Link className="hm-link" href={href("upload") as string}>Upload</Link>
        ) : href("photos") ? (
          <Link className="hm-link" href={href("photos") as string}>Open photo library</Link>
        ) : null}
      </div>
      {progress === null ? (
        <NotLoaded />
      ) : funnel === null ? (
        <>
          <div className="hm-ov-lead hm-ov-lead--text"><strong>No photos yet</strong></div>
          <p className="hm-ov-quiet">
            {raceDayAhead ? "Photos arrive after race day. " : ""}
            {photographers === null
              ? "Photographers upload from Upload once the event has them assigned."
              : photographers > 0
                ? `${count(photographers)} ${plural(photographers, "photographer is", "photographers are")} assigned and can upload from Upload.`
                : "No photographers are assigned yet. Assign them in Staff."}
          </p>
        </>
      ) : (
        <>
          <div className="hm-ov-lead"><strong>{funnel.livePercent}%</strong><span>of uploaded photos are live for runners</span></div>
          <ol className="hm-ov-funnel" aria-label="Photos from upload to published">
            {funnel.rows.map((row) => (
              <li key={row.key}>
                <span className="hm-ov-funnel__name">{row.name}</span>
                <span className="hm-ov-funnel__bar" aria-hidden="true"><span style={{ width: `${row.width}%` }} /></span>
                <span className="hm-ov-funnel__n">{count(row.count)}</span>
                <span className="hm-ov-funnel__note">{row.note}{row.alert ? <> <b>{row.alert}</b></> : null}</span>
              </li>
            ))}
          </ol>
          <p className="hm-ov-quiet">Updates when you reload.</p>
        </>
      )}
    </section>
  ) : null;

  const salesPanel = can.billing ? (
    <section className="hm-ov-panel" aria-labelledby="sales-title">
      <div className="hm-ov-panel__head">
        <h2 id="sales-title">Sales</h2>
        {href("sales") ? <Link className="hm-link" href={href("sales") as string}>Sales</Link> : null}
      </div>
      {sales === null ? (
        <NotLoaded />
      ) : totals.length <= 1 ? (
        <div className="hm-ov-lead hm-ov-lead--text">
          <strong>{totals.length === 0 ? "None yet" : formatMoneyShort(totals[0]!.netMinor, totals[0]!.currency)}</strong>
          <span>net sales</span>
        </div>
      ) : null}
      <dl className="hm-ov-kv">
        {sales !== null && totals.length > 1
          ? totals.map((total) => (
              <div key={total.currency}><dt>Net sales, {total.currency}</dt><dd>{formatMoneyShort(total.netMinor, total.currency)}</dd></div>
            ))
          : null}
        {single ? <div><dt>Each photo</dt><dd>{formatMoneyShort(single.priceMinor, single.currency)}</dd></div> : null}
        {bundle ? <div><dt>All of a runner’s photos</dt><dd>{formatMoneyShort(bundle.priceMinor, bundle.currency)}</dd></div> : null}
        <div><dt>Gallery</dt><dd>{galleryModeLabel(event.galleryMode).replace(" gallery", "")}</dd></div>
        {href("coupons") ? (
          <div><dt>Coupons</dt><dd><Link className="hm-link" href={href("coupons") as string}>Manage<span className="visually-hidden"> coupons</span></Link></dd></div>
        ) : null}
      </dl>
    </section>
  ) : null;

  const team = can.staff || can.review || can.manage ? (
    <section className="hm-ov-panel" aria-labelledby="team-title">
      <div className="hm-ov-panel__head">
        <h2 id="team-title">Team and privacy</h2>
        {href("staff") ? <Link className="hm-link" href={href("staff") as string}>Event team</Link> : null}
      </div>
      {can.staff ? (
        photographers === null ? (
          <NotLoaded />
        ) : (
          <div className="hm-ov-lead"><strong>{count(photographers)}</strong><span>{plural(photographers, "photographer", "photographers")} assigned</span></div>
        )
      ) : null}
      <dl className="hm-ov-kv">
        {href("review") ? (
          <div><dt>Photo review</dt><dd><Link className="hm-link" href={href("review") as string}>Open<span className="visually-hidden"> photo review</span></Link></dd></div>
        ) : null}
        {face ? (
          <div>
            <dt>Face search</dt>
            <dd><span className={face.searchEnabled ? "hm-ov-tag hm-ov-tag--on" : "hm-ov-tag hm-ov-tag--off"}>{face.searchEnabled ? "On" : "Off"}</span></dd>
          </div>
        ) : null}
        <div><dt>Selfies deleted</dt><dd>Within 24 hours</dd></div>
      </dl>
    </section>
  ) : null;

  const runnerPage = !uploadOnly ? (
    <section className="hm-ov-panel" aria-labelledby="look-title">
      <div className="hm-ov-panel__head">
        <h2 id="look-title">Runner page</h2>
        {href("details") ? <Link className="hm-link" href={href("details") as string}>Details and branding</Link> : null}
      </div>
      <p className="hm-ov-quiet">What runners see on the event page.</p>
      <dl className="hm-ov-kv">
        <div><dt>Cover photo</dt><dd>{event.hasCover ? "Set" : "Not set"}</dd></div>
        <div><dt>Logo</dt><dd>{event.hasLogo ? "Set" : "Not set"}</dd></div>
        <div>
          <dt>Brand colour</dt>
          <dd>
            {event.brandPrimaryColor ? (
              <><span className="hm-ov-swatch" style={{ background: event.brandPrimaryColor }} aria-hidden="true" />Set</>
            ) : "Not set"}
          </dd>
        </div>
      </dl>
    </section>
  ) : null;

  const small = settingUp ? [] : [salesPanel, team, runnerPage].filter(Boolean);

  return (
    <div className="hm hm-ov">
      <div>
        <nav aria-label="Breadcrumb">
          <ol className="hm-ov-crumbs">
            <li>{org.name}</li>
            <li><Link href={orgBase} prefetch={false}>{eventsLabel}<LinkPending /></Link></li>
            <li aria-current="page">{event.name}</li>
          </ol>
        </nav>
        <div className="hm-ov-head">
          {event.hasCover ? (
            <span className="hm-photo hm-ov-head__cover">
              {/* The staff proxy authorises each request and streams the image. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`${base}/branding/cover`} alt="" decoding="async" fetchPriority="high" />
            </span>
          ) : (
            <span className="hm-ov-head__cover hm-ov-head__cover--none">No cover yet</span>
          )}
          <div>
            <h1>{event.name}</h1>
            <dl className="hm-ov-facts">
              {facts.map((fact) => (
                <div key={fact.label}>
                  <dt>{fact.icon}<span className="visually-hidden">{fact.label}</span></dt>
                  <dd>{fact.value}</dd>
                </div>
              ))}
            </dl>
          </div>
          {event.status === "published" || transitions.length > 0 ? (
            <div className="hm-ov-acts">
              {event.status === "published" ? (
                <Link className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn" href={`/events/${event.id}`}>
                  <Icon d="M8 5H5v10h10v-3M11 4h5v5M16 4l-7 7" />
                  View runner page<span className="visually-hidden">, opens the public event page</span>
                </Link>
              ) : null}
              {transitions.map((t) => (
                <form key={t.status} action={changeEventStatus}>
                  {ids}
                  <input type="hidden" name="status" value={t.status} />
                  {t.confirm ? (
                    <ConfirmDialog label={t.label} title={t.confirm.title} body={t.confirm.body} className="hm-ov-plain" />
                  ) : (
                    <button
                      type="submit"
                      className="hm-btn hm-btn--primary hm-btn--small hm-ov-btn"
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
                <p className="hm-ov-acts__why" id="publish-why">
                  Set a start date first. <Link className="hm-link" href={`${base}/details`}>Add it in Details</Link>
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>

      <Flash params={await searchParams} />
      {can.manage ? <ReviewNotices event={event} /> : null}

      <section aria-labelledby="journey-title">
        <h2 className="visually-hidden" id="journey-title">Where this event is</h2>
        <ol className="hm-ov-journey">
          {journey.map((stage) => (
            <li
              key={stage.key}
              className={`is-${stage.state}`}
              style={stage.fill !== undefined ? ({ "--fill": `${stage.fill}%` } as CSSProperties) : undefined}
            >
              <span className={stage.key === "closes" ? "hm-ov-jmark hm-ov-jmark--finish" : "hm-ov-jmark"} aria-hidden="true">
                {stage.state === "done" && stage.key !== "closes" ? <Tick /> : null}
              </span>
              <span className="hm-ov-jstage">
                {stage.title}
                <span className="visually-hidden">, {stage.state === "done" ? "Done" : stage.state === "now" ? "Now" : "Next"}</span>
              </span>
              {stage.state === "now" ? <span className="hm-ov-jnow" aria-hidden="true">Now</span> : null}
              <span className="hm-ov-jline">{stage.line}</span>
              {stage.sub ? <span className="hm-ov-jsub">{stage.sub}</span> : null}
            </li>
          ))}
        </ol>
        {event.status === "archived" ? <p className="hm-ov-quiet hm-ov-journey__note">{ARCHIVED_NOTE}</p> : null}
      </section>

      {settingUp ? (
        <section className="hm-ov-panel" aria-labelledby="checklist-title">
          <div className="hm-ov-panel__head">
            <div>
              <h2 id="checklist-title">Get ready for race day</h2>
              <p className="hm-ov-quiet">{done} of {steps.length} done. {DRAFT_NOTE}</p>
            </div>
            <span className="hm-ov-progress" style={{ "--steps": steps.length } as CSSProperties} role="img" aria-label={`${done} of ${steps.length} steps done`}>
              {steps.map((step, index) => <span key={step.key} className={index < done ? "on" : undefined} />)}
            </span>
          </div>
          <ol className="hm-ov-todo">
            {steps.map((step, index) => (
              <li key={step.key} className={step.done ? "hm-ov-todo__item hm-ov-todo__item--done" : "hm-ov-todo__item"}>
                <span className="hm-ov-todo__mark" aria-hidden="true">{step.done ? <Tick /> : index + 1}</span>
                <strong>{step.title}{step.done ? <span className="visually-hidden"> (done)</span> : null}</strong>
                <span>{step.detail}</span>
                <Link className="hm-link" href={`${base}/${step.path}`}>{step.action}<span className="visually-hidden">: {step.title}</span></Link>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {showNeeds ? (
        <section className="hm-ov-needs" aria-labelledby="needs-title">
          <div className="hm-ov-needs__head">
            <h2 id="needs-title">Needs you</h2>
            {needs.length > 0 ? <span>{needs.length} {plural(needs.length, "thing", "things")}</span> : null}
          </div>
          {needs.length === 0 ? (
            <p className="hm-ov-clear">Nothing needs you right now.</p>
          ) : (
            <ul>
              {needs.map((item) => (
                <li key={item.text} className={`hm-ov-need hm-ov-need--${item.tone}`}>
                  <span className="hm-ov-need__n">{item.n}</span>
                  <strong>{item.text}</strong>
                  {item.href ? <Link className="hm-link" href={item.href}>{item.action}</Link> : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {uploadOnly ? (
        <section className="hm-ov-panel hm-ov-callout" aria-labelledby="upload-title">
          <h2 id="upload-title">Upload photos</h2>
          <p className="hm-ov-quiet">Add your photos for this event. They are checked and processed before anyone sees them.</p>
          <Link className="hm-btn hm-btn--primary hm-btn--small hm-ov-btn" href={`${base}/upload`}>Open upload</Link>
        </section>
      ) : null}

      {photos || fee ? (
        <div className={photos && fee ? "hm-ov-grid hm-ov-grid--a" : "hm-ov-grid"}>
          {photos}
          {fee}
        </div>
      ) : null}

      {/* P6-069: once there are photos. It loads its own figures, after the page. */}
      {can.manage && event.status === "published" && !noPhotos ? (
        <Suspense fallback={<TellRunnersLoading />}>
          <TellRunners client={client} event={event} platformAdmin={viewer.platformAdmin}
            processing={progress ? Math.max(0, progress.validationPendingCount) + Math.max(0, progress.processingCount) : 0} />
        </Suspense>
      ) : null}

      {small.length > 0 ? (
        <div className={`hm-ov-grid hm-ov-grid--b hm-ov-grid--${small.length}`}>{small}</div>
      ) : null}

      <section className="hm-ov-panel" aria-labelledby="courses-title">
        <div className="hm-ov-panel__head">
          <h2 id="courses-title">Courses and checkpoints</h2>
          {can.manage ? <Link className="hm-link" href={`${base}/races`}>Edit races</Link> : null}
        </div>
        {activeRaces.length === 0 ? (
          <p className="hm-ov-quiet">
            No races yet.{can.manage ? <> <Link className="hm-link" href={`${base}/races`}>Add the first race</Link>.</> : null}
          </p>
        ) : (
          <ul className="hm-ov-courses">
            {activeRaces.map((race) => {
              const course = courseOf(race);
              const scaleClass = ["hm-ov-scale", course.even ? "hm-ov-scale--even" : "", course.marks.length === 1 ? "hm-ov-scale--one" : ""]
                .filter(Boolean)
                .join(" ");
              return (
                <li key={course.id} className="hm-ov-course">
                  <span className="hm-ov-course__name">
                    <strong>{course.name}</strong>
                    <span>{course.summary}</span>
                  </span>
                  {course.marks.length === 0 ? (
                    <p className="hm-ov-course__none">
                      No checkpoints yet.{can.manage ? <> <Link className="hm-link" href={`${base}/races`}>Add checkpoints<span className="visually-hidden"> to {course.name}</span></Link></> : null}
                    </p>
                  ) : (
                    <div className="hm-ov-course__line">
                      <ol className={scaleClass} aria-label={`Checkpoints along the ${course.name} course`}>
                        {course.marks.map((mark) => (
                          <li key={mark.id} style={{ "--at": `${mark.at}%` } as CSSProperties}>
                            <span>{mark.name}{mark.km ? <small>{mark.km}</small> : null}</span>
                          </li>
                        ))}
                      </ol>
                      {course.even ? <p className="hm-ov-course__none">Spaced evenly until distances are set.</p> : null}
                    </div>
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
