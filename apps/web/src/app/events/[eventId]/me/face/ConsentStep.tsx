"use client";

import { useEffect, useState } from "react";
import { useFormStatus } from "react-dom";

import type { ConsentKind } from "../../../../../lib/face.ts";

export interface ConsentItem {
  kind: ConsentKind;
  title: string;
  body: string;
  agree: string;
}

function AgreeButton({ ready, label }: { ready: boolean; label: string }) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="button-primary" disabled={!ready || pending}>
      {pending ? "Saving your agreement…" : label}
    </button>
  );
}

/**
 * The agreement step. Every box starts unticked and is ticked by the runner; the button
 * works only once each one is ticked. Without JavaScript the boxes are still `required`,
 * so the browser refuses the form, and the server grants only the boxes it receives.
 */
export function ConsentStep({
  action,
  policyVersion,
  items,
}: {
  action: (formData: FormData) => Promise<void>;
  policyVersion: string;
  items: ConsentItem[];
}) {
  const [ticked, setTicked] = useState<Partial<Record<ConsentKind, boolean>>>({});
  // Until the page is interactive the button stays enabled and `required` does the checking.
  const [interactive, setInteractive] = useState(false);
  useEffect(() => setInteractive(true), []);

  const left = items.filter((item) => !ticked[item.kind]).length;
  return (
    <form action={action} className="consent-panel">
      <input type="hidden" name="policyVersion" value={policyVersion} />
      {items.map((item) => {
        const agreed = Boolean(ticked[item.kind]);
        return (
          <div key={item.kind} className={agreed ? "consent-option is-agreed" : "consent-option"}>
            <h3 id={`consent-${item.kind}`}>{item.title}</h3>
            <p id={`consent-text-${item.kind}`}>{item.body}</p>
            <label className="consent-tick">
              <input
                type="checkbox"
                name="consent"
                value={item.kind}
                required
                checked={agreed}
                onChange={(event) => setTicked((now) => ({ ...now, [item.kind]: event.target.checked }))}
                aria-describedby={`consent-text-${item.kind}`}
              />
              <span>{item.agree}</span>
            </label>
          </div>
        );
      })}
      <div className="consent-submit">
        <AgreeButton ready={!interactive || left === 0} label="Agree and continue" />
        <p className="consent-hint" role="status">
          {left === 0
            ? "Ready. Your agreement is recorded when you continue."
            : `Tick ${items.length === 1 ? "the box" : left === items.length ? "each box" : "the remaining box"} to continue.`}
        </p>
      </div>
    </form>
  );
}
