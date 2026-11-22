"use client";

import { clearUploadPlans } from "../lib/upload-storage.ts";

/** Clears local upload recovery data before the server-side sign-out runs. */
export default function SignOutForm({ action }: { action: () => Promise<never> }) {
  return (
    <form
      action={action}
      onSubmit={() => {
        try { clearUploadPlans(window.localStorage); } catch { /* storage may be blocked */ }
      }}
    >
      <button type="submit" className="secondary">Sign out</button>
    </form>
  );
}
