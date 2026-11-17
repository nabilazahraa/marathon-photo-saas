export interface WebConfig {
  /** Base URL of the FastAPI service, reached from the Next.js server only. */
  apiBaseUrl: string | null;
  /** Public origin of this dashboard, used to build the sign-in callback URL. */
  webOrigin: string | null;
}

function httpUrl(value: string | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if ((url.protocol !== "http:" && url.protocol !== "https:") || url.username || url.password) {
      return null;
    }
    return url.toString().replace(/\/+$/, "");
  } catch {
    return null;
  }
}

export function readConfig(env: Record<string, string | undefined> = process.env): WebConfig {
  const webOrigin = httpUrl(env.MARATHON_WEB_ORIGIN);
  return {
    apiBaseUrl: httpUrl(env.MARATHON_API_BASE_URL),
    webOrigin: webOrigin ? new URL(webOrigin).origin : null,
  };
}
