/**
 * P4-010: the runner's sign-in, gallery and selfie pages moved onto the event page. Their
 * old addresses redirect there, carrying only fixed query keys (renamed where the event
 * page uses another key), each at most 512 characters; anything else is dropped.
 */
export type KeyMap = readonly (readonly [from: string, to: string])[];

export const SIGN_IN_KEYS: KeyMap = [["step", "step"], ["error", "error"], ["notice", "notice"]];
export const GALLERY_KEYS: KeyMap = [["cursor", "cursor"], ["n", "n"], ["e", "e"]];
export const SELFIE_KEYS: KeyMap = [["n", "fn"], ["e", "fe"], ["c", "fc"], ["a", "fa"]];

export function eventPageTarget(
  eventId: string,
  query: Record<string, string | string[] | undefined>,
  keys: KeyMap,
  hash = "",
): string {
  const kept = new URLSearchParams();
  for (const [from, to] of keys) {
    const value = query[from];
    if (typeof value === "string" && value.length <= 512) kept.set(to, value);
  }
  const search = kept.toString();
  return `/events/${eventId}${search ? `?${search}` : ""}${hash}`;
}
