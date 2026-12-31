import { useSyncExternalStore } from "react";

const never = () => () => {};

/**
 * P6-066: false in the server's HTML and while the page's script loads, then true.
 * A button whose "Are you sure?" exists only in script stays disabled until then: a plain form
 * post works without script, so an early press would run the action without asking. Disable
 * every submit button of that form, the hidden box's too, so Enter cannot send it either.
 */
export function useScriptReady(): boolean {
  return useSyncExternalStore(never, () => true, () => false);
}
