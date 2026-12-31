import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { formatDate } from "../../../../components/format.ts";
import { adminUrl, first } from "../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import {
  count, dayLabel, period, PERIODS, SOURCE_NAMES, steps, type AdminStatistics,
} from "../../../../lib/statistics.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { AdminHead, AdminSection } from "../AdminParts.tsx";
import { DailyChart } from "./DailyChart.tsx";
import "./statistics.css";

export const metadata = { title: "Statistics · Fotosho" };

/**
 * P6-065: how often the website is visited and how far runners get, from daily totals only
 * (the approved canvas "Fotosho statistics page", 1 January 2027).
 */
export default async function AdminStatisticsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const eventId = parseUuid(first(params.eventId)) ?? undefined;
  const days = period(first(params.days));
  const asTable = first(params.view) === "table";
  const data = await load(client.get<AdminStatistics>("/v1/admin/statistics", { days, eventId }));
  const here = (view?: string) => adminUrl("/dashboard/admin/statistics", { eventId, days, view });
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Statistics"
        lede="How often fotosho is visited, and how far runners get. Daily totals only, nothing about any one person." />
      <form method="get" className="hm-ad-find">
        <label className="hm-ad-field hm-st-pick"><span>Event</span>
          <select name="eventId" defaultValue={eventId ?? ""}>
            <option value="">All events</option>
            {data.choices.map((event) => <option key={event.id} value={event.id}>{event.name}</option>)}
          </select></label>
        <label className="hm-ad-field hm-st-pick"><span>Dates</span>
          <select name="days" defaultValue={days}>
            {PERIODS.map((n) => <option key={n} value={n}>Last {n} days</option>)}
          </select></label>
        <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Show</button>
        {data.firstDay && data.countingSince ? (
          <p className="hm-st-when">
            {data.firstDay === data.lastDay ? dayLabel(data.lastDay, "long") : `${dayLabel(data.firstDay, "long")} to ${dayLabel(data.lastDay, "long")}`}
            {data.firstDay === data.countingSince ? ", since counting started" : ""}
          </p>
        ) : null}
      </form>

      {data.firstDay ? <Figures data={data} forEvent={eventId !== undefined} asTable={asTable} switchHref={here(asTable ? undefined : "table")} /> : (
        <p className="hm-ad-empty">Nothing has been counted yet. The numbers appear here after the next visit to the website.</p>
      )}

      <section className="hm-ad-side" aria-labelledby="hm-st-never">
        <h2 id="hm-st-never">What we never save here</h2>
        <p>No names, emails, bib numbers or faces. No cookies, and nothing is sent to another company. The numbers count visits, not people: one runner who comes back twice is two visits.</p>
        <p className="hm-ad-side__foot">Days follow Pakistan time. Signed-in staff, test payments and free orders are left out.</p>
      </section>
    </main>
  );
}

function Figures({ data, forEvent, asTable, switchHref }: {
  data: AdminStatistics; forEvent: boolean; asTable: boolean; switchHref: string;
}) {
  const figures: [string, number, string][] = [
    ["Visits", data.visits, forEvent ? "To this event’s page" : "Every page, whole website"],
    ["Runner sign-ins", data.signIns, "With the emailed code"],
    ["Galleries opened", data.galleries, "After signing in"],
    ["Orders paid", data.ordersPaid, `Out of ${count(data.ordersStarted)} started`],
  ];
  return (
    <>
      <ul className="hm-ad-stand hm-st-stand" aria-label="Totals for these dates">
        {figures.map(([what, value, then], i) => (
          <li key={what} className={i === 0 ? "is-key" : undefined}>
            <span className="hm-ad-stand__n">{count(value)}</span>
            <span className="hm-ad-stand__what">{what}</span>
            <span className="hm-ad-stand__then">{then}</span>
          </li>
        ))}
      </ul>

      <AdminSection id="hm-st-steps" title="Where runners stop"
        note="Each bar is a step on the way to buying photos. A big drop shows where to look first.">
        <ol className="hm-st-steps">
          {steps(data).map((step) => (
            <li key={step.label}>
              <span className="hm-st-steps__what">{step.label}</span>
              <span className="hm-st-steps__bar" aria-hidden="true"><i style={{ width: `${step.width}%` }} /></span>
              <span className="hm-st-steps__n">{count(step.value)}</span>
              <span className="hm-st-steps__note">{step.note}</span>
            </li>
          ))}
        </ol>
      </AdminSection>

      <div className="hm-st-two">
        <AdminSection id="hm-st-days" title="Visits each day"
          tools={<Link className="hm-link hm-st-switch" href={switchHref} scroll={false}>{asTable ? "Show as a chart" : "Show as a table"}</Link>}>
          {asTable ? (
            <div className="hm-ad-pane hm-st-pane" tabIndex={0} role="region" aria-label="Visits each day, scrolls">
              <table className="hm-ad-tbl">
                <caption className="visually-hidden">Visits each day, newest first</caption>
                <thead><tr><th scope="col">Day</th><th scope="col" className="hm-ad-num">Visits</th></tr></thead>
                <tbody>{data.days.toReversed().map((d) => (
                  <tr key={d.day}><td>{dayLabel(d.day, "long")}</td><td className="hm-ad-num">{count(d.visits)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          ) : <DailyChart days={data.days} />}
        </AdminSection>
        <AdminSection id="hm-st-from" title="Where visits came from">
          <div className="hm-ad-grp"><dl>
            {SOURCE_NAMES.map(([source, name]) => <div key={source}><dt>{name}</dt><dd>{count(data.sources[source])}</dd></div>)}
          </dl></div>
        </AdminSection>
      </div>

      {forEvent ? null : (
        <AdminSection id="hm-st-events" title="By event">
          {data.events.length ? (
            <div className="hm-ad-wrap">
              <table className="hm-ad-tbl hm-st-tbl">
                <caption className="visually-hidden">Totals for each event, most visited first</caption>
                <thead><tr><th scope="col">Event</th><th scope="col" className="hm-ad-num">Visits</th><th scope="col" className="hm-ad-num">Sign-ins</th>
                  <th scope="col" className="hm-ad-num">Galleries</th><th scope="col" className="hm-ad-num">Orders paid</th></tr></thead>
                <tbody>{data.events.map((event) => (
                  <tr key={event.id}>
                    <td><Link className="hm-link" href={`/dashboard/admin/events/${event.id}`}>{event.name}</Link>
                      {event.startsAt ? <span className="hm-ad-meta">{formatDate(event.startsAt, event.timezoneName)}</span> : null}</td>
                    <td className="hm-ad-num">{count(event.visits)}</td><td className="hm-ad-num">{count(event.signIns)}</td>
                    <td className="hm-ad-num">{count(event.galleries)}</td><td className="hm-ad-num">{count(event.ordersPaid)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p className="hm-ad-empty">No event page was opened in these dates.</p>}
        </AdminSection>
      )}
    </>
  );
}
