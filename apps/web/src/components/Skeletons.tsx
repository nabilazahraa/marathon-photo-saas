import type { CSSProperties, ReactNode } from "react";

/*
 * P6-013: loading states for dashboard pages. A route's loading.tsx shows one of these the moment
 * a link is clicked, inside the layout that stays on screen (sidebar, page title), until the
 * page's data arrives. Presentational only: no data, no client code. The shapes echo the pages
 * (summary tiles, a card of rows) without pretending to be a particular page.
 */

function Bone({ width, height = 12, style }: { width: string | number; height?: number; style?: CSSProperties }) {
  return <span className="skel" style={{ width, height, ...style }} />;
}

/** Says "Loading" once to assistive technology; the shapes themselves are hidden from it. */
function LoadingRegion({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="skel-region" role="status">
      <span className="visually-hidden">{label}</span>
      <div aria-hidden="true">{children}</div>
    </div>
  );
}

function TileBones() {
  return (
    <ul className="tiles">
      {[0, 1, 2, 3].map((index) => (
        <li key={index}>
          <Bone width="45%" height={11} />
          <Bone width="32%" height={26} style={{ marginTop: 6 }} />
          <Bone width="58%" height={10} style={{ marginTop: 6 }} />
        </li>
      ))}
    </ul>
  );
}

function CardBones({ rows = 5 }: { rows?: number }) {
  return (
    <div className="card skel-card">
      <Bone width="28%" height={16} />
      <Bone width="46%" height={11} />
      <div className="skel-rows">
        {Array.from({ length: rows }, (_, index) => (
          <div className="skel-row" key={index}>
            <Bone width={40} height={40} />
            <span className="skel-lines">
              <Bone width={`${64 - (index % 3) * 12}%`} height={12} />
              <Bone width={`${38 - (index % 2) * 10}%`} height={10} />
            </span>
            <Bone width={76} height={30} />
          </div>
        ))}
      </div>
    </div>
  );
}

/** A page heading placeholder, for pages whose layout does not draw the heading. */
function HeadBones() {
  return (
    <div className="skel-head">
      <span className="skel-lines">
        <Bone width={140} height={11} />
        <Bone width={200} height={30} />
      </span>
      <Bone width={128} height={40} />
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
 * their way, so this fills the two columns of the dashboard shell.
 */
export function ShellSkeleton() {
  return (
    <>
      <aside className="sidebar skel-sidebar" aria-hidden="true">
        <Bone width={132} height={24} />
        <Bone width="100%" height={64} style={{ borderRadius: 12 }} />
        <span className="skel-nav">
          {[82, 64, 74, 58, 70, 62, 78, 54].map((width, index) => (
            <Bone key={index} width={`${width}%`} height={13} />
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

/** Platform admin pages: the top bar stays; the page draws its own main area. */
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
