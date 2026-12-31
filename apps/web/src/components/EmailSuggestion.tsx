"use client";

import { useEffect, useRef, useState } from "react";
import { suggestEmail } from "../lib/email-suggestion.ts";

/** Long enough not to correct a domain that is still being typed. */
const PAUSE_MS = 500;

/**
 * P6-064: under an email field, offers the address with its provider's typo corrected. Tapping it
 * fills the field in; ignoring it changes nothing and never holds up the form. The field itself
 * stays plain server markup, so it works the same without script.
 */
export function EmailSuggestion({ inputId }: { inputId: string }) {
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const field = () => document.getElementById(inputId) as HTMLInputElement | null;

  useEffect(() => {
    const input = field();
    if (!input) return;
    // The suggestion moves the submit button down, so it never appears during a tap or click:
    // the button would slip away from under the finger and the tap would be lost.
    let pressed = false;
    const check = () => {
      if (!pressed) setSuggestion(suggestEmail(input.value));
    };
    const press = () => { pressed = true; };
    const release = () => {
      pressed = false;
      clearTimeout(timer.current);
      timer.current = setTimeout(check, PAUSE_MS);
    };
    const typed = () => {
      clearTimeout(timer.current);
      const next = suggestEmail(input.value);
      // A suggestion that no longer fits goes at once; a new one waits for a pause.
      setSuggestion((shown) => (shown === next ? shown : null));
      timer.current = setTimeout(check, PAUSE_MS);
    };
    // Typed or filled in by the browser before the script was ready.
    timer.current = setTimeout(check, PAUSE_MS);
    input.addEventListener("input", typed);
    document.addEventListener("pointerdown", press);
    document.addEventListener("pointerup", release);
    document.addEventListener("pointercancel", release);
    return () => {
      clearTimeout(timer.current);
      input.removeEventListener("input", typed);
      document.removeEventListener("pointerdown", press);
      document.removeEventListener("pointerup", release);
      document.removeEventListener("pointercancel", release);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inputId]);

  const accept = () => {
    const input = field();
    if (!input || !suggestion) return;
    clearTimeout(timer.current);
    input.value = suggestion;
    setSuggestion(null);
    input.focus();
  };

  // Always in the page, so a screen reader announces the suggestion when it appears.
  return (
    <div className="hm-suggest" role="status">
      {suggestion ? (
        <button type="button" onClick={accept}>
          Did you mean <b>{suggestion}</b>?
        </button>
      ) : null}
    </div>
  );
}
