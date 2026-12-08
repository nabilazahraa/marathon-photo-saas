import type { ReactNode } from "react";
import { PublicFooter, PublicHeader } from "./PublicChrome.tsx";

/**
 * Shared layout for the public policy and information pages (P4-002, FR-PUB-04). The text
 * was approved by the project owner on 8 December 2026; a change to it needs her approval.
 */

export function PolicyPage({ title, eyebrow, children }: { title: string; eyebrow: string; children: ReactNode }) {
  return (
    <>
      <PublicHeader />
      <main className="directory-main event-detail policy-page" id="main-content">
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        {children}
      </main>
      <PublicFooter />
    </>
  );
}
