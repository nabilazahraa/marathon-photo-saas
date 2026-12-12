"use client";

import { useFormStatus } from "react-dom";

/**
 * Submit button for upload forms: while the form's action runs it is disabled (so a file
 * cannot be sent twice) and shows a spinner beside it with a status for screen readers.
 */
export function UploadSubmitButton({
  label = "Upload",
  pendingLabel = "Uploading…",
  className = "secondary",
}: {
  label?: string;
  pendingLabel?: string;
  className?: string;
}) {
  const { pending } = useFormStatus();
  return (
    <span className="upload-submit">
      <button type="submit" className={className} disabled={pending} aria-disabled={pending}>
        {pending ? pendingLabel : label}
      </button>
      {pending ? <span className="spinner" aria-hidden="true" /> : null}
      <span className="visually-hidden" role="status" aria-live="polite">
        {pending ? pendingLabel : ""}
      </span>
    </span>
  );
}
