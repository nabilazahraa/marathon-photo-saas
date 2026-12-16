import type { ReactNode } from "react";
import { Icon } from "./Icon.tsx";
import { PublicFooter, PublicHeader } from "./PublicChrome.tsx";

type IconName = Parameters<typeof Icon>[0]["name"];

/** Layout for the public information pages (About, For organizers, photo discovery). */
export function InfoPage({
  eyebrow,
  title,
  lead,
  actions,
  children,
}: {
  eyebrow: string;
  title: ReactNode;
  lead: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <PublicHeader />
      <main className="directory-main info-page" id="main-content">
        <section className="info-hero" aria-labelledby="info-title">
          <p className="eyebrow"><span className="status-dot" /> {eyebrow}</p>
          <h1 id="info-title">{title}</h1>
          <p className="info-lead">{lead}</p>
          {actions ? <div className="info-actions">{actions}</div> : null}
        </section>
        {children}
      </main>
      <PublicFooter />
    </>
  );
}

export function InfoSection({
  id,
  eyebrow,
  title,
  intro,
  children,
}: {
  id: string;
  eyebrow: string;
  title: ReactNode;
  intro?: string;
  children?: ReactNode;
}) {
  return (
    <section className="info-section" aria-labelledby={`${id}-title`}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 id={`${id}-title`}>{title}</h2>
      {intro ? <p className="info-intro">{intro}</p> : null}
      {children}
    </section>
  );
}

export function InfoCards({ items }: { items: { icon?: IconName; title: string; body: ReactNode }[] }) {
  return (
    // Six cards read better as two rows of three than as four and two.
    <ul className={items.length % 3 === 0 ? "info-cards info-cards-3" : "info-cards"}>
      {items.map((item) => (
        <li key={item.title}>
          {item.icon ? <span className="info-card-icon" aria-hidden="true"><Icon name={item.icon} size={20} /></span> : null}
          <h3>{item.title}</h3>
          <p>{item.body}</p>
        </li>
      ))}
    </ul>
  );
}

export function InfoSteps({ steps }: { steps: { title: string; body: ReactNode }[] }) {
  return (
    // role="list" keeps list semantics in Safari, which drops them with list-style: none.
    <ol className="info-steps" role="list">
      {steps.map((step) => (
        <li key={step.title}>
          <h3>{step.title}</h3>
          <p>{step.body}</p>
        </li>
      ))}
    </ol>
  );
}
