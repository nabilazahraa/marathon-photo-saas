import type { CSSProperties, ReactNode } from "react";

/*
 * P6-013: loading states for dashboard pages. A route's loading.tsx shows one of these the moment
 * a link is clicked, inside the layout that stays on screen (sidebar, page title), until the
 * page's data arrives. Presentational only: no data, no client code. The shapes echo the pages
 * (summary tiles, a list of rows) without pretending to be a particular page.
 * P6-041 (round 36d/e): still shapes in flat paper tones, nothing moves (hm-skel- in globals.css).
 */

type Size = "xs" | "sm" | "md" | "lg" | "sq" | "btn";

function Bone({ width, size }: { width: string | number; size: Size }) {
  const style = { "--w": typeof width === "number" ? `${width}px` : width } as CSSProperties;
  return <span className={`hm-skel hm-skel--${size}`} style={style} />;
}

/** Says "Loading" once to assistive technology; the shapes themselves are hidden from it. */
function LoadingRegion({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="hm-skel-region" role="status">
      <span className="visually-hidden">{label}</span>
      <div aria-hidden="true">{children}</div>
    </div>
  );
}

function TileBones() {
  return (
    <ul className="hm-skel-tiles">
      {[0, 1, 2, 3].map((index) => (
        <li key={index}>
          <Bone width="44%" size="xs" />
          <Bone width="34%" size="lg" />
          <Bone width="62%" size="xs" />
        </li>
      ))}
    </ul>
  );
}

function CardBones({ rows = 5 }: { rows?: number }) {
  return (
    <div className="hm-skel-card">
      <Bone width="26%" size="md" />
      <Bone width="44%" size="xs" />
      <ul className="hm-skel-rows">
        {Array.from({ length: rows }, (_, index) => (
          <li key={index}>
            <Bone width={40} size="sq" />
            <span className="hm-skel-lines">
              <Bone width={`${64 - (index % 3) * 12}%`} size="sm" />
              <Bone width={`${38 - (index % 2) * 10}%`} size="xs" />
            </span>
            <Bone width={76} size="btn" />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A page heading placeholder, for pages whose layout does not draw the heading. */
function HeadBones() {
  return (
    <div className="hm-skel-head">
      <Bone width={120} size="xs" />
      <Bone width={200} size="lg" />
    </div>
  );
}

/** Event pages: the event layout keeps the sidebar and the page title on screen. */
export function EventPageSkeleton() {
  return (
    <LoadingRegion label="Loading page">
      <TileBones />
      <CardBones />
    </LoadingRegion>
  );
}

/** Organization pages (events, staff, payouts): their heading is part of the page, so it loads too. */
export function OrgPageSkeleton() {
  return (
    <LoadingRegion label="Loading page">
      <HeadBones />
      <TileBones />
      <CardBones />
    </LoadingRegion>
  );
}

/**
 * Moving between the organization pages and an event: both the sidebar and the page are on
 * their way, so this fills the two columns of the dashboard shell. The sidebar's shapes are faint
 * on ink.
 */
export function ShellSkeleton() {
  return (
    <>
      <aside className="sidebar hm-skel-sidebar" aria-hidden="true">
        <Bone width={132} size="lg" />
        <span className="hm-skel-sidecard" />
        <span className="hm-skel-nav">
          {[82, 64, 74, 58, 70, 62, 78, 54].map((width, index) => (
            <Bone key={index} width={`${width}%`} size="sm" />
          ))}
        </span>
      </aside>
      <main id="main-content" className="app-main">
        <LoadingRegion label="Loading page">
          <HeadBones />
          <TileBones />
          <CardBones />
        </LoadingRegion>
      </main>
    </>
  );
}

/** Platform admin pages: the admin sidebar stays; the heading and six rows load, no figures. */
export function AdminPageSkeleton() {
  return (
    <main id="main-content" className="app-main">
      <LoadingRegion label="Loading page">
        <HeadBones />
        <CardBones rows={6} />
      </LoadingRegion>
    </main>
  );
}
