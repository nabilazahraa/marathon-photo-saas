"use server";

import { parseRetryForm, retryPath, type AdminJobRetryView } from "../../../../lib/failed-jobs.ts";
import { act, staffClient } from "../../../../server/staff.ts";

const PATH = "/dashboard/admin/jobs";

export async function retryFailedJob(form: FormData) {
  await act(
    PATH,
    async () => {
      const job = parseRetryForm(form);
      const result = await (await staffClient()).send<AdminJobRetryView>("POST", retryPath(job), {
        body: {},
      });
      return result.transitioned ? "retry_queued" : "retry_unchanged";
    },
    "retry_refused",
  );
}
