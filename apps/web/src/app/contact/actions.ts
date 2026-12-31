"use server";

import { sendHelpMessage } from "../../lib/support.ts";
import type { HelpFormState } from "../../lib/support-form.ts";
import { participantApi } from "../../server/participant.ts";

/** P6-063: the help form on the Contact page and in the Help panel. */
export async function sendMessage(_state: HelpFormState, form: FormData): Promise<HelpFormState> {
  return sendHelpMessage(await participantApi(), form);
}
