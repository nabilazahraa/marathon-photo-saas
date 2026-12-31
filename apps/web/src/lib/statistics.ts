/** P6-065: the platform admin's Statistics page. Display helpers over the API's daily totals. */
import type { VisitSource } from "./visit-count.ts";

export interface AdminStatistics {
  countingSince: string | null; firstDay: string | null; lastDay: string;
  visits: number; eventPages: number; signIns: number; galleries: number;
  ordersStarted: number; ordersPaid: number;
  days: { day: string; visits: number }[];
  sources: Record<VisitSource, number>;
  events: {
    id: string; name: string; startsAt: string | null; timezoneName: string;
    visits: number; signIns: number; galleries: number; ordersPaid: number;
  }[];
  choices: { id: string; name: string }[];
}

export const PERIODS = ["7", "30", "90"] as const;
export type Period = (typeof PERIODS)[number];
export function period(value: string): Period {
  return PERIODS.find((days) => days === value) ?? "30";
}

export const SOURCE_NAMES: [VisitSource, string][] = [
  ["unknown", "Not known, or typed the address"],
  ["instagram", "Instagram"],
  ["google", "Google"],
  ["facebook", "Facebook"],
  ["other", "Other websites"],
];

export const count = (value: number) => value.toLocaleString("en-GB");

/** The API's calendar days ("2027-01-01") have no time, so they are written as they stand. */
export function dayLabel(day: string, style: "short" | "long" = "short"): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", day: "numeric", month: style === "long" ? "long" : "short",
    ...(style === "long" ? { year: "numeric" } : {}),
  }).format(new Date(`${day}T00:00:00Z`));
}

export interface Step { label: string; value: number; width: number; note: string }

/** The steps to buying photos. Counts are of visits, so a step can be larger than the one before. */
export function steps(data: AdminStatistics): Step[] {
  const rows: [string, number][] = [
    ["Opened an event page", data.eventPages],
    ["Signed in with the email code", data.signIns],
    ["Opened their gallery", data.galleries],
    ["Started to pay", data.ordersStarted],
    ["Finished paying", data.ordersPaid],
  ];
  const widest = Math.max(1, ...rows.map(([, value]) => value));
  return rows.map(([label, value], i) => {
    const before = i ? rows[i - 1]![1] : 0;
    const share = Math.round((value / before) * 100);
    const note = i === 0 ? "Everyone starts here"
      : before === 0 ? "Nobody at the step before"
        : value > before ? "More than the step before"
          : `${share === 0 && value > 0 ? "Under 1" : share}% of the step before`;
    return { label, value, width: (value / widest) * 100, note };
  });
}

/** Gridlines at round numbers, at most four, and the top of the scale just above the highest day. */
export function scale(highest: number): { top: number; lines: number[] } {
  const rough = Math.max(highest, 1) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough)!);
  const lines: number[] = [];
  for (let line = step; line <= Math.max(highest, 1); line += step) lines.push(line);
  return { top: Math.max(highest, 1) * 1.04, lines };
}

/** First, last and up to two days between, for the axis. */
export function axisDays(length: number): number[] {
  if (length <= 4) return Array.from({ length }, (_, i) => i);
  return [0, Math.round((length - 1) / 3), Math.round(((length - 1) * 2) / 3), length - 1];
}
