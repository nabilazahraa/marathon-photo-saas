"use client";

import type { KeyboardEvent, ReactNode } from "react";

/**
 * P6-029 review round 1: Enter on a mode's radio row must not switch the gallery. Chrome submits
 * a form on Enter in a radio and presses its first enabled submit button, even a hidden one
 * (it skips a disabled default button), so the key is stopped here. Without script the page's
 * hidden default buttons and the action's check that the button matches the picked row still
 * keep an Enter from switching.
 */
export function stopEnterOnRadio(event: { key: string; target: unknown; preventDefault(): void }): void {
  const target = event.target as { tagName?: unknown; type?: unknown } | null;
  if (event.key === "Enter" && target?.tagName === "INPUT" && target.type === "radio") event.preventDefault();
}

export function ModeFieldset({ className, children }: { className: string; children: ReactNode }) {
  return (
    <fieldset className={className} onKeyDown={(event: KeyboardEvent<HTMLFieldSetElement>) => stopEnterOnRadio(event)}>
      {children}
    </fieldset>
  );
}
