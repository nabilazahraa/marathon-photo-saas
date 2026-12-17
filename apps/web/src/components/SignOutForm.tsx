"use client";

import { clearUploadPlans } from "../lib/upload-storage.ts";

/** Clears local upload recovery data before the server-side sign-out runs. */
export default function SignOutForm({ action, buttonClassName = "secondary" }: { action: () => Promise<never>; buttonClassName?: string }) {
  return (
    <form
      action={action}
      onSubmit={() => {
        try { clearUploadPlans(window.localStorage); } catch { /* storage may be blocked */ }
      }}
    >
      <button type="submit" className={buttonClassName}>Sign out</button>
    </form>
  );
}
