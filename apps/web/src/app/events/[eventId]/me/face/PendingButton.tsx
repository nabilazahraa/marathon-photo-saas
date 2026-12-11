"use client";

import { useFormStatus } from "react-dom";

/** A submit button that cannot be pressed twice while its form's action is running. */
export function PendingButton({
  label,
  pendingLabel,
  className,
  disabled = false,
}: {
  label: string;
  pendingLabel: string;
  className?: string;
  disabled?: boolean;
}) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className={className} disabled={disabled || pending}>
      {pending ? pendingLabel : label}
    </button>
  );
}
