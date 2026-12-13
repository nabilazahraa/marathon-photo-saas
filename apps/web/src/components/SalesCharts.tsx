import { formatMinor } from "./format.ts";
import { bucketLabel, bucketSales, percent, salesChart, type SalesCurrencySummary } from "../lib/sales.ts";

/**
 * P5-014: server-rendered charts for the sales page. One series per chart (no legend; the
 * title names it). Every column is focusable and carries its value as a tooltip, and the same
 * numbers are in the table view below each chart, so nothing depends on hovering or on colour.
 * Colours were checked with the dataviz palette validator against the white card surface.
 */

const PERIOD_TITLE = { day: "Sales per day", week: "Sales per week", month: "Sales per month" } as const;

export function SalesOverTime({
  summary,
  from,
  to,
  timeZone,
}: {
  summary: SalesCurrencySummary;
  from: string | null;
  to: string | null;
  timeZone: string;
}) {
  const { size, buckets } = bucketSales(summary.days, from, to);
  const chart = salesChart(buckets, size);
  const titleId = `sales-time-${summary.currency}`;
  const best = buckets.reduce<(typeof buckets)[number] | null>((top, b) => (b.salesMinor > (top?.salesMinor ?? 0n) ? b : top), null);
  return (
    <figure className="card sales-chart" aria-labelledby={titleId}>
      <figcaption>
        <h3 id={titleId}>
          {PERIOD_TITLE[size]} <span className="muted">({summary.currency})</span>
        </h3>
        <p className="hint">
          What runners paid, by the day each order was paid ({timeZone} time). Refunds are not taken off here.
          {best ? ` Best ${size}: ${bucketLabel(best, size)}, ${formatMinor(best.salesMinor.toString(), summary.currency)}.` : ""}
        </p>
      </figcaption>
      {buckets.length === 0 ? (
        <p className="muted">No paid orders in this range.</p>
      ) : (
        <div className="sales-chart-scroll">
          <svg
            viewBox={`0 0 ${chart.width} ${chart.height}`}
            role="group"
            aria-label={`${PERIOD_TITLE[size]} in ${summary.currency}, ${buckets.length} periods. The table below lists every value.`}
            className="sales-svg"
          >
            {chart.ticks.map((tick) => (
              <g key={tick.label} className="sales-axis">
                <line x1={chart.plot.left} x2={chart.plot.right} y1={tick.y} y2={tick.y} />
                <text x={chart.plot.left - 8} y={tick.y} dy="0.32em" textAnchor="end">
                  {tick.label}
                </text>
              </g>
            ))}
            {chart.bars.map((bar, i) => {
              const band = (chart.plot.right - chart.plot.left) / chart.bars.length;
              const value = formatMinor(bar.bucket.salesMinor.toString(), summary.currency);
              const orders = `${bar.bucket.orders} paid ${bar.bucket.orders === 1 ? "order" : "orders"}`;
              return (
                <g key={bar.bucket.start} className="sales-bar" tabIndex={0} aria-label={`${bar.label}: ${value}, ${orders}`}>
                  <title>{`${bar.label}: ${value} · ${orders}`}</title>
                  {/* The hit area is the whole column band, not only the painted bar. */}
                  <rect x={chart.plot.left + i * band} y={chart.plot.top} width={band} height={chart.plot.bottom - chart.plot.top} fill="transparent" />
                  {bar.path ? <path d={bar.path} /> : null}
                </g>
              );
            })}
            <line className="sales-baseline" x1={chart.plot.left} x2={chart.plot.right} y1={chart.plot.bottom} y2={chart.plot.bottom} />
            {chart.labelled.map((i) => {
              const bar = chart.bars[i]!;
              return (
                <text key={bar.bucket.start} className="sales-date" x={bar.x + bar.width / 2} y={chart.plot.bottom + 18} textAnchor="middle">
                  {bar.label}
                </text>
              );
            })}
          </svg>
        </div>
      )}
      {buckets.length > 0 ? (
        <details className="inline-more">
          <summary>Show as a table</summary>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{size === "day" ? "Day" : size === "week" ? "Week" : "Month"}</th>
                  <th scope="col">Paid orders</th>
                  <th scope="col">Sales</th>
                </tr>
              </thead>
              <tbody>
                {buckets.map((bucket) => (
                  <tr key={bucket.start}>
                    <td>{bucketLabel(bucket, size)}</td>
                    <td className="num">{bucket.orders}</td>
                    <td className="num">{formatMinor(bucket.salesMinor.toString(), summary.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </figure>
  );
}

/** Single photos against packages, at list price: a tall segmented bar with its legend. */
export function ProductSplit({ summary }: { summary: SalesCurrencySummary }) {
  const photo = BigInt(summary.photoListMinor);
  const pack = BigInt(summary.packageListMinor);
  const whole = photo + pack;
  // The two shares always add up to 100.
  const photoShare = percent(photo, whole) ?? 0;
  const parts = [
    { key: "photo", name: "Single photos", sold: summary.photosSold, minor: photo, share: photoShare, className: "seg-photo" },
    { key: "package", name: "All-photo packages", sold: summary.packagesSold, minor: pack, share: whole > 0n ? 100 - photoShare : 0, className: "seg-package" },
  ];
  const titleId = `split-${summary.currency}`;
  return (
    <section className="card" aria-labelledby={titleId}>
      <h3 id={titleId} style={{ marginTop: 0 }}>
        What sold <span className="muted">({summary.currency})</span>
      </h3>
      {whole === 0n ? (
        <p className="muted">Nothing sold in this range.</p>
      ) : (
        <>
          <div
            className="segbar"
            role="img"
            aria-label={parts.map((p) => `${p.name} ${p.share}%`).join(", ")}
          >
            {parts.map((part) => {
              const share = part.share;
              if (part.minor === 0n) return null;
              return (
                <span
                  key={part.key}
                  className={part.className}
                  style={{ flexGrow: Number(part.minor) }}
                  title={`${part.name}: ${formatMinor(part.minor.toString(), summary.currency)} (${share}%)`}
                >
                  {share >= 12 ? `${share}%` : ""}
                </span>
              );
            })}
          </div>
          <ul className="seg-legend">
            {parts.map((part) => (
              <li key={part.key}>
                <span className={`seg-key ${part.className}`} aria-hidden="true" />
                <span>
                  <strong>{part.sold}</strong> {part.name.toLowerCase()} ·{" "}
                  {formatMinor(part.minor.toString(), summary.currency)}
                  <span className="muted"> ({part.share}%)</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="hint">
            At list price, before coupon discounts
            {summary.discountMinor !== "0" ? ` (${formatMinor(summary.discountMinor, summary.currency)} off in total)` : ""}.
          </p>
        </>
      )}
    </section>
  );
}
