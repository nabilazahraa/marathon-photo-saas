import Link from "next/link";
import { redirect, unstable_rethrow } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import {
  KEY_RULES,
  MODES,
  MODE_LABEL,
  MODE_WHAT,
  countText,
  modeFact,
  modeNow,
  modeWarnings,
  parseGalleryMode,
  pricesOf,
  runnersSee,
  sellingText,
  switchLines,
  type GalleryMode,
  type ModeFacts,
} from "../../../../../../../lib/gallery-mode.ts";
import type { EventPayments } from "../../../../../../../lib/payouts.ts";
import type { SalesSummary } from "../../../../../../../lib/sales.ts";
import type { Page, Price } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { updateGalleryMode } from "./actions.ts";
import { ModeFieldset } from "./ModeFieldset.tsx";
import "./gallery-mode.css";

/** The strip's figures and the runner previews are extras: one that can't be read is said so. */
async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    return null;
  }
}

const NoteIcon = () => (
  <svg className="hm-gm-ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" /><path d="M10 9v5M10 6.5v.01" /></svg>
);

/**
 * P6-029, from the approved round 25 boards (StaffEventGallery-5c7v, StaffEventGallerySwitch-q4qo,
 * StaffEventGalleryStates-5vtv): the mode now with who has bought and whether selling is on, the
 * three modes with what runners see in each, and, once another mode is picked, what switching
 * changes for runners with lime Switch to and Keep. The switch panels are shown by CSS (:has), so
 * the page needs no script. Owners, admins and assigned billing staff, as before.
 */
export default async function GalleryModePage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const api = `/v1/organizer/events/${event.id}`;
  const [setting, priceList, payments, summary] = await Promise.all([
    load(client.get<{ eventId: string; mode: GalleryMode }>(`${api}/gallery-mode`)),
    optional(client.get<Page<Price>>(`${api}/pricing`)),
    optional(client.get<EventPayments>(`${api}/payments`)),
    optional(client.get<SalesSummary>(`${api}/sales/summary`)),
  ]);
  // Anything unknown reads as paid, the mode that promises the least (as galleryModeLabel does).
  const current = parseGalleryMode(setting.mode) ?? "paid";
  const facts: ModeFacts = {
    mode: current,
    published: event.status === "published",
    prices: priceList ? pricesOf(priceList.items) : null,
    selling: payments ? { enabled: payments.enabled === true, currency: payments.currency } : null,
  };
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const now = modeNow(facts);
  const sell = sellingText(facts.selling);
  const notes = modeWarnings(facts);
  const buyers = summary ? summary.buyers : null;

  return (
    <div className="hm hm-gm">
      <p className="hm-gm-lede">
        How runners get their photos from this event: they buy them, they get them free, or they come with the race entry.
      </p>
      <Flash params={await searchParams} />

      <section className="hm-gm-stand" aria-labelledby="gm-stand-title">
        <h2 id="gm-stand-title" className="visually-hidden">How runners get photos now</h2>
        <ul className="hm-gm-stand__row">
          <li className="hm-gm-stand__c is-key">
            <span className="hm-gm-stand__n">{now.name}</span>
            <span className="hm-gm-stand__what">{now.what}</span>
            <span className="hm-gm-stand__then">{now.then}</span>
          </li>
          <li className="hm-gm-stand__c">
            {summary && buyers !== null ? (
              <>
                <span className="hm-gm-stand__n">{countText(buyers)}</span>
                <span className="hm-gm-stand__what">{buyers === 1 ? "Runner has bought photos" : "Runners have bought photos"}</span>
                <span className="hm-gm-stand__then">Of {countText(summary.registeredRunners)} registered.</span>
              </>
            ) : (
              <>
                <span className="hm-gm-stand__n hm-gm-stand__n--text">Not loaded</span>
                <span className="hm-gm-stand__what">Runners who have bought photos</span>
                <span className="hm-gm-stand__then">Reload to try again.</span>
              </>
            )}
          </li>
          <li className="hm-gm-stand__sell">
            <p><strong>{sell.strong}</strong>{sell.rest}</p>
            <p><Link className="hm-link" href={`${base}/pricing`}>Prices and fees<LinkPending /></Link></p>
          </li>
        </ul>
      </section>

      {notes.map((note) => (
        <p key={note.key} className="hm-gm-note" role="note">
          <NoteIcon />
          <span>
            {note.text}
            {note.key === "no-prices" ? <> <Link className="hm-link" href={`${base}/pricing`}>Set prices<LinkPending /></Link></> : null}
            {note.key === "selling-off" ? <> <Link className="hm-link" href={`${base}/sales`}>Sales and refunds<LinkPending /></Link></> : null}
          </span>
        </p>
      ))}

      <form className="hm-gm-form" action={updateGalleryMode}>
        {/* Enter in a radio row must not switch (review round 1). Browsers press the form's first
            submit button on Enter, even a hidden one. The first is disabled, so browsers that
            follow the spec submit nothing; Chrome skips a disabled one, so the second sends no
            mode, which the action refuses. With script, ModeFieldset stops the key first. */}
        <button type="submit" disabled hidden aria-hidden="true" tabIndex={-1} />
        <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
        <input type="hidden" name="organizationId" value={org.id} />
        <input type="hidden" name="eventId" value={event.id} />
        <div className="hm-gm-main">
          <section className="hm-gm-sec" aria-labelledby="gm-opts-title">
            <div className="hm-gm-sec__head">
              <h2 id="gm-opts-title">How runners get photos</h2>
              <p>One mode for the whole event.</p>
            </div>
            <ModeFieldset className="hm-gm-opts">
              <legend className="visually-hidden">Gallery mode</legend>
              <ul className="hm-gm-optlist">
                {MODES.map((mode) => {
                  const isNow = mode === current;
                  const fact = modeFact(mode);
                  const sees = runnersSee(mode, facts);
                  return (
                    <li key={mode} className={`hm-gm-opt hm-gm-opt--${mode}${isNow ? " is-now" : ""}`}>
                      {/* Named "pick", not "mode": the Switch button sends the mode it names. */}
                      <label className="hm-gm-opt__pick">
                        <input type="radio" name="pick" value={mode} defaultChecked={isNow} aria-describedby={`gm-${mode}-about`} />
                        <span className="hm-gm-opt__name">{MODE_LABEL[mode]}</span>
                        {isNow ? <span className="hm-gm-tag">Now</span> : null}
                      </label>
                      <div className="hm-gm-opt__body" id={`gm-${mode}-about`}>
                        <p className="hm-gm-opt__what">{MODE_WHAT[mode]}</p>
                        <p className={fact.bad ? "hm-gm-opt__fact is-bad" : "hm-gm-opt__fact"}>{fact.text}</p>
                      </div>
                      <div className="hm-gm-sees">
                        <span className="hm-gm-sees__h">Runners see</span>
                        <p className="hm-gm-sees__line">{sees.line}</p>
                        {sees.button ? (
                          <span className="hm-gm-sees__btn">
                            <span className="visually-hidden">A button: </span>
                            {sees.button}
                          </span>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </ModeFieldset>
          </section>
          <p className="hm-gm-pick">Pick another mode to see what changes for runners before you switch.</p>
        </div>

        <div className="hm-gm-side">
          <section className="hm-gm-key" aria-labelledby="gm-key-title">
            <h2 id="gm-key-title">Before you switch</h2>
            <dl>
              {KEY_RULES.map((rule) => (
                <div key={rule.term}>
                  <dt>{rule.term}</dt>
                  <dd>{rule.text}</dd>
                </div>
              ))}
            </dl>
          </section>
          {MODES.filter((mode) => mode !== current).map((to) => (
            <section key={to} className={`hm-gm-chg hm-gm-chg--${to}`} aria-labelledby={`gm-to-${to}`}>
              <h2 id={`gm-to-${to}`}>Switching from {MODE_LABEL[current]} to {MODE_LABEL[to]}</h2>
              <ul>
                {switchLines(current, to, facts).map((line) => <li key={line}>{line}</li>)}
              </ul>
              <div className="hm-gm-acts">
                <button type="submit" name="mode" value={to} className="hm-btn hm-btn--primary">Switch to {MODE_LABEL[to]}</button>
                <button type="reset" className="hm-gm-plain">Keep {MODE_LABEL[current]}</button>
              </div>
            </section>
          ))}
        </div>
      </form>
    </div>
  );
}
