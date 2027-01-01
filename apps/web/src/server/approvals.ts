import "server-only";
import { cache } from "react";
import type { Approval } from "../lib/approvals.ts";
import { load, staffClient } from "./staff.ts";

/** The approval queue, read once per server render (the sidebar's count and the page). */
const readQueue = cache(async (): Promise<Approval[]> => {
  const client = await staffClient();
  return (await client.get<{ items: Approval[] }>("/v1/admin/approvals")).items;
});

export async function approvalQueue(): Promise<Approval[]> {
  return load(readQueue());
}

/** The sidebar's number: left out, never an error, when it cannot be read. */
export async function approvalCount(): Promise<number> {
  try {
    return (await readQueue()).length;
  } catch {
    return 0;
  }
}
