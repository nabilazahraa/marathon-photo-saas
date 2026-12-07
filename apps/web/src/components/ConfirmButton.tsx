"use client";

import type { ButtonHTMLAttributes } from "react";

/**
 * A submit button that asks before a hard-to-undo action. The server action still validates
 * and authorizes everything; this only guards against a slip of the hand.
 */
export default function ConfirmButton({
  confirm,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { confirm: string }) {
  return (
    <button
      type="submit"
      {...props}
      onClick={(event) => {
        if (!window.confirm(confirm)) event.preventDefault();
      }}
    />
  );
}
