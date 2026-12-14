/**
 * Error-boundary state for a branding card's failed save. Next's own control flow (the
 * redirect that ends every save and remove, and not-found or sign-in fallbacks) is passed on
 * to Next's boundaries; anything else is a failed save, shown in the card.
 *
 * Next marks those errors with a digest, which its own boundaries check the same way
 * (isNextRouterError). tests/cover-crop.test.ts checks this against Next's real errors.
 */
export function isNextControlFlow(error: unknown): boolean {
  if (typeof error !== "object" || error === null || !("digest" in error)) return false;
  const digest = (error as { digest: unknown }).digest;
  return typeof digest === "string" && (digest.startsWith("NEXT_REDIRECT") || digest.startsWith("NEXT_HTTP_ERROR_FALLBACK"));
}

export function saveFailure(error: unknown): { failed: true } {
  if (isNextControlFlow(error)) throw error;
  return { failed: true };
}
