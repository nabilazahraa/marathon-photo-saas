"use server";

import { redirect } from "next/navigation";
import { stopPhotoEmails } from "../../../lib/photo-email-stop.ts";
import { stopTokenFrom } from "../../../lib/photo-emails.ts";
import { participantApi } from "../../../server/participant.ts";

/** P6-069: the button on /emails/stop. The token leaves the address once it has worked. */
export async function stopEmails(form: FormData): Promise<never> {
  const token = stopTokenFrom(form.get("token"));
  const outcome = await stopPhotoEmails(await participantApi(), token);
  if (outcome === "stopped") redirect("/emails/stop?done=1");
  redirect(outcome === "unavailable" && token ? `/emails/stop?t=${token}&again=1` : "/emails/stop");
}
