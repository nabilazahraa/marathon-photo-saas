import { axisDays, count, dayLabel, scale, type AdminStatistics } from "../../../../lib/statistics.ts";

const W = 720;
const H = 200;

/** Which way a label leans so that it stays inside the chart. */
const lean = (at: number) => (at < 0.12 ? "start" : at > 0.88 ? "end" : "mid");

/** Visits each day as one row of columns. The same numbers are one link away as a table. */
export function DailyChart({ days }: { days: AdminStatistics["days"] }) {
  const highest = Math.max(...days.map((d) => d.visits));
  const peak = days.findIndex((d) => d.visits === highest);
  const { top, lines } = scale(highest);
  const slot = W / days.length;
  const width = Math.min(slot * 0.82, 40);
  const middle = (i: number) => (i + 0.5) / days.length;
  const first = days[0]!, last = days[days.length - 1]!, best = days[peak]!;
  return (
    <div className="hm-st-chart">
      <div className="hm-st-chart__y" aria-hidden="true">
        {[0, ...lines].map((line) => <span key={line} style={{ bottom: `${(line / top) * 100}%` }}>{count(line)}</span>)}
      </div>
      <div className="hm-st-chart__plot">
        {highest > 0 && (
          <span className={`hm-st-chart__peak is-${lean(middle(peak))}`} style={{ left: `${middle(peak) * 100}%` }} aria-hidden="true">
            <strong>{count(highest)}</strong> on {dayLabel(best.day)}
          </span>
        )}
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
          aria-label={`Visits each day, ${dayLabel(first.day, "long")} to ${dayLabel(last.day, "long")}. ${highest > 0 ? `The highest was ${count(highest)} on ${dayLabel(best.day, "long")}.` : "No visits."}`}>
          <g className="hm-st-chart__grid">
            {lines.map((line) => <line key={line} x1={0} x2={W} y1={H - (line / top) * H} y2={H - (line / top) * H} />)}
          </g>
          <g className="hm-st-chart__bars">
            {days.map((d, i) => {
              const x = middle(i) * W - width / 2;
              const height = (d.visits / top) * H;
              const r = Math.min(4, height, width / 2);
              return (
                <g key={d.day}>
                  {/* The whole column answers the pointer, also on a day with few visits. */}
                  <rect className="hm-st-chart__hit" x={i * slot} y={0} width={slot} height={H} />
                  {height > 0 && <path d={`M${x} ${H}V${H - height + r}q0-${r} ${r}-${r}h${width - 2 * r}q${r} 0 ${r} ${r}V${H}z`} />}
                  <title>{`${dayLabel(d.day)}: ${count(d.visits)} ${d.visits === 1 ? "visit" : "visits"}`}</title>
                </g>
              );
            })}
          </g>
        </svg>
        <div className="hm-st-chart__x" aria-hidden="true">
          {axisDays(days.length).map((i) => (
            <span key={i} className={`is-${lean(middle(i))}`} style={{ left: `${middle(i) * 100}%` }}>{dayLabel(days[i]!.day)}</span>
          ))}
        </div>
      </div>
    </div>
  );
}
