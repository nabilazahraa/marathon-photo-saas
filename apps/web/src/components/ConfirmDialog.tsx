"use client";

import { useId, useRef } from "react";
import { useScriptReady } from "../lib/script-ready.ts";

/**
 * P6-020: a submit button that asks in a box on the page before a hard-to-undo action (round
 * 16c). It sits inside the action's form: Cancel closes the box, the second button submits the
 * form. P6-066: until the page's script is ready both buttons are disabled, so the action never
 * runs without asking. The server action still validates and authorizes everything.
 * P6-024 added the optional `points` (a list under the sentence), `confirmLabel` (the box's
 * button when it differs from the trigger) and `hiddenLabel` (said only to screen readers after
 * the trigger's label); without them the box is unchanged. `switchOn` draws the trigger as an
 * on/off switch (role="switch") that asks before it turns off.
 */
export function ConfirmDialog({
  label,
  title,
  body,
  className,
  points,
  confirmLabel,
  hiddenLabel,
  switchOn,
}: {
  label: string;
  title: string;
  body: string;
  className?: string;
  points?: readonly string[];
  confirmLabel?: string;
  hiddenLabel?: string;
  switchOn?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const ready = useScriptReady();
  return (
    <>
      <button
        type="submit"
        disabled={!ready}
        className={className}
        aria-haspopup="dialog"
        role={switchOn === undefined ? undefined : "switch"}
        aria-checked={switchOn}
        onClick={(event) => {
          const dialog = ref.current;
          if (dialog && typeof dialog.showModal === "function") {
            event.preventDefault();
            dialog.showModal();
          }
        }}
      >
        {label}
        {hiddenLabel ? <span className="visually-hidden">{hiddenLabel}</span> : null}
      </button>
      <dialog ref={ref} className="hm-confirm" aria-labelledby={`${id}-title`} aria-describedby={`${id}-body`}>
        <h2 id={`${id}-title`}>{title}</h2>
        <div id={`${id}-body`}>
          <p>{body}</p>
          {points && points.length > 0 ? <ul className="hm-confirm__points">{points.map((point) => <li key={point}>{point}</li>)}</ul> : null}
        </div>
        <div className="hm-confirm__acts">
          <button type="button" className="hm-confirm__cancel" onClick={() => ref.current?.close()}>
            Cancel
          </button>
          {/* Closing first: a refused change returns to this page with the form kept, and an
              open box would cover its error message. The submission still goes ahead. */}
          <button type="submit" disabled={!ready} className="hm-btn hm-btn--secondary hm-btn--small" onClick={() => ref.current?.close()}>
            {confirmLabel ?? label}
          </button>
        </div>
      </dialog>
    </>
  );
}
