import type { ReactNode } from "react";
import { plural, type MatchRunner, type RunnerView } from "../../../../../../../lib/match-review.ts";

/** P6-027 (round 23): pieces shared by the runner list and a runner's page. */
export function Icon({ d, children }: { d?: string; children?: ReactNode }) {
  return <svg className="hm-rv-ico" viewBox="0 0 20 20" aria-hidden="true">{d ? <path d={d} /> : children}</svg>;
}

export const ICONS = {
  search: <Icon><circle cx="9" cy="9" r="5" /><path d="m13 13 4 4" /></Icon>,
  bib: <Icon><rect x="4" y="4" width="12" height="12" rx="1" /><path d="M7.5 8h5M7.5 11h5" /></Icon>,
  face: <Icon><circle cx="10" cy="8" r="3.2" /><path d="M4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5" /></Icon>,
  warn: <Icon><path d="M10 3 2.5 16.5h15z" /><path d="M10 8v4M10 14.5v.01" /></Icon>,
  hand: <Icon d="M7 10V4.5a1.2 1.2 0 0 1 2.4 0V9M9.4 9V3.5a1.2 1.2 0 0 1 2.4 0V9M11.8 9V4.5a1.2 1.2 0 0 1 2.4 0V11c0 3-2 6-5 6-2 0-3-1-4.5-3L3 11.5a1.2 1.2 0 0 1 2-1.3L7 12" />,
  next: <Icon d="m8 5 5 5-5 5" />,
  back: <Icon d="M12 5 7 10l5 5" />,
  open: <Icon d="M11 4h5v5M16 4l-7 7M14 12v4H4V6h4" />,
  check: <Icon d="m5 10 3.5 3.5L15 7" />,
  plus: <Icon d="M10 4v12M4 10h12" />,
  minus: <Icon d="M4 10h12" />,
};

/** Find a runner by bib: the list page resolves it and opens the runner's page. */
export function BibFind({ action, view, value }: { action: string; view: RunnerView; value: string }) {
  return (
    <form method="get" action={action} className="hm-rv-find" role="search">
      <label htmlFor="bib-search" className="visually-hidden">Find a runner by bib number</label>
      {view === "all" ? <input type="hidden" name="view" value="all" /> : null}
      <input id="bib-search" name="bib" defaultValue={value} maxLength={32} placeholder="Find a bib, e.g. 0042" inputMode="text" autoComplete="off" />
      <button type="submit" className="hm-rv-plain">{ICONS.search}Find</button>
    </form>
  );
}

/** A runner's counts, as the API reports them; the waiting count in red. */
export function RunnerCounts({ runner, photos }: { runner: MatchRunner; photos?: boolean }) {
  return (
    <>
      {photos ? <span>{plural(runner.photos, "photo")}</span> : null}
      {runner.waiting > 0 ? <span className="hm-rv-tag hm-rv-tag--wait">{runner.waiting.toLocaleString("en-GB")} waiting for you</span> : null}
      {runner.shown > 0 ? <span>{runner.shown.toLocaleString("en-GB")} shown</span> : null}
      {runner.rejected > 0 ? <span>{runner.rejected.toLocaleString("en-GB")} rejected</span> : null}
      {runner.hiddenByRunner > 0 ? <span>{runner.hiddenByRunner.toLocaleString("en-GB")} hidden by runner</span> : null}
      {runner.outdated > 0 ? <span>{runner.outdated.toLocaleString("en-GB")} out of date</span> : null}
      {runner.noLongerMatching > 0 ? (
        <span>{runner.noLongerMatching.toLocaleString("en-GB")} no longer {runner.noLongerMatching === 1 ? "matches" : "match"}</span>
      ) : null}
    </>
  );
}
