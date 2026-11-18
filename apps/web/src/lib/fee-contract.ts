import { ApiError, type ApiClient } from "./api-client.ts";
import { parseUuid } from "./ids.ts";
import type { AdminSavedFeeContract } from "./types.ts";

export type FeeContractState =
  | { kind: "initial" | "invalid" | "empty" | "error" }
  | { kind: "found"; contract: AdminSavedFeeContract };

/** Selectors identify the requested pair; only the API grants authority. */
export async function loadFeeContract(
  client: ApiClient,
  platformAdmin: boolean,
  organizationParam: unknown,
  eventParam: unknown,
): Promise<FeeContractState> {
  if (!platformAdmin) throw new ApiError(403, "forbidden");
  if (organizationParam === undefined && eventParam === undefined) return { kind: "initial" };
  const organizationId = parseUuid(organizationParam);
  const eventId = parseUuid(eventParam);
  if (!organizationId || !eventId) return { kind: "invalid" };
  try {
    const contract = await client.get<AdminSavedFeeContract>(
      `/v1/admin/organizations/${organizationId}/events/${eventId}/fee-contract`,
    );
    if (contract.organizationId !== organizationId || contract.eventId !== eventId) {
      return { kind: "error" };
    }
    return { kind: "found", contract };
  } catch (error) {
    // Expired sessions and revoked admin rights use the shared page guards.
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) throw error;
    if (error instanceof ApiError && error.status === 404) return { kind: "empty" };
    return { kind: "error" };
  }
}
