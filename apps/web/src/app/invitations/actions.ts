"use server";

import { revalidatePath } from "next/cache";
import { acceptOwnInvitation } from "../../lib/invitations.ts";
import { act, staffClient } from "../../server/staff.ts";

export async function acceptInvitation(form: FormData): Promise<never> {
  return act("/invitations", async () => {
    const client = await staffClient();
    const path = await acceptOwnInvitation(client, form);
    revalidatePath("/dashboard", "layout");
    revalidatePath("/invitations");
    return { notice: "invitation_accepted", path };
  });
}
