"use client";

import { useId, useRef } from "react";

/**
 * P6-020: a submit button that asks in a box on the page before a hard-to-undo action (round
 * 16c). It sits inside the action's form: Cancel closes the box, the second button submits the
 * form. Without script support the button submits straight away, as the old browser prompt
 * did when it could not run. The server action still validates and authorizes everything.
 */
export function ConfirmDialog({
  label,
  title,
  body,
  className,
  points,
}: {
  label: string;
  title: string;
  body: string;
  className?: string;
  /** P6-023: consequences listed under the sentence, one a line. */
  points?: readonly string[];
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  return (
    <>
      <button
        type="submit"
        className={className}
        aria-haspopup="dialog"
        onClick={(event) => {
          const dialog = ref.current;
          if (dialog && typeof dialog.showModal === "function") {
            event.preventDefault();
            dialog.showModal();
          }
        }}
      >
        {label}
      </button>
      <dialog ref={ref} className="hm-confirm" aria-labelledby={`${id}-title`} aria-describedby={`${id}-body`}>
        <h2 id={`${id}-title`}>{title}</h2>
        <p id={`${id}-body`}>{body}</p>
        {points && points.length > 0 ? (
          <ul className="hm-confirm__points">
            {points.map((point) => <li key={point}>{point}</li>)}
          </ul>
        ) : null}
        <div className="hm-confirm__acts">
          <button type="button" className="hm-confirm__cancel" onClick={() => ref.current?.close()}>
            Cancel
          </button>
          {/* Closing first: a refused change returns to this page with the form kept, and an
              open box would cover its error message. The submission still goes ahead. */}
          <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small" onClick={() => ref.current?.close()}>
            {label}
          </button>
        </div>
      </dialog>
    </>
  );
}
