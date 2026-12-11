"use client";

import { useEffect, useRef, useState } from "react";

import type { ConsentKind } from "../../../../../lib/face.ts";
import { PendingButton } from "./PendingButton.tsx";

export interface ConsentItem {
  kind: ConsentKind;
  title: string;
  body: string;
  agree: string;
}

/**
 * The agreement step. Every box starts unticked and is ticked by the runner; the button
 * works only once each one is ticked, and the server grants only the boxes it receives.
 * The boxes themselves are the state: what the page shows as agreed is read from them, so
 * a tick made before the page became interactive is kept, and the browser is asked not to
 * restore ticks from an earlier visit.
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
  const form = useRef<HTMLFormElement>(null);
  const [ticked, setTicked] = useState<ConsentKind[]>([]);
  // Until the page is interactive the button stays enabled and `required` does the checking.
  const [interactive, setInteractive] = useState(false);

  function sync() {
    const boxes = form.current?.querySelectorAll<HTMLInputElement>('input[name="consent"]') ?? [];
    setTicked(Array.from(boxes).filter((box) => box.checked).map((box) => box.value as ConsentKind));
  }

  useEffect(() => {
    sync();
    setInteractive(true);
    // A page restored from the back/forward cache may show an agreement that is already recorded.
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", restored);
    return () => window.removeEventListener("pageshow", restored);
  }, []);

  const left = items.filter((item) => !ticked.includes(item.kind)).length;
  // React clears the boxes when the action ends without leaving the page (a failed save);
  // the reset event fires before they are cleared, so they are read again just after.
  return (
    <form ref={form} action={action} className="consent-panel" autoComplete="off" onReset={() => setTimeout(sync)}>
      <input type="hidden" name="policyVersion" value={policyVersion} />
      {items.map((item) => (
        <div key={item.kind} className={ticked.includes(item.kind) ? "consent-option is-agreed" : "consent-option"}>
          <h3 id={`consent-${item.kind}`}>{item.title}</h3>
          <p id={`consent-text-${item.kind}`}>{item.body}</p>
          <label className="consent-tick">
            <input
              type="checkbox"
              name="consent"
              value={item.kind}
              required
              autoComplete="off"
              onChange={sync}
              aria-describedby={`consent-text-${item.kind}`}
            />
            <span>{item.agree}</span>
          </label>
        </div>
      ))}
      <div className="consent-submit">
        <PendingButton
          className="button-primary"
          label="Agree and continue"
          pendingLabel="Saving your agreement…"
          disabled={interactive && left > 0}
        />
        <p className="consent-hint" role="status">
          {left === 0
            ? "Ready. Your agreement is recorded when you continue."
            : `Tick ${items.length === 1 ? "the box" : left === items.length ? "each box" : "the remaining box"} to continue.`}
        </p>
      </div>
    </form>
  );
}
