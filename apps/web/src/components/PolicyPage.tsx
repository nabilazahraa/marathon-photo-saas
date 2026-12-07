import type { ReactNode } from "react";
import { PublicFooter, PublicHeader } from "./PublicChrome.tsx";

/**
 * Shared layout for the public policy and information pages (P4-002, FR-PUB-04). The text
 * is a draft until the project owner supplies or approves it; DRAFT_NOTICE says so on the
 * page and is removed when the approved text lands.
 */
export const DRAFT_NOTICE = "Draft text, awaiting approval by the project owner.";

export function PolicyPage({ title, eyebrow, children }: { title: string; eyebrow: string; children: ReactNode }) {
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail policy-page" id="main-content">
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        <p className="flash notice" role="note">{DRAFT_NOTICE}</p>
        {children}
      </main>
      <PublicFooter />
    </>
  );
}
