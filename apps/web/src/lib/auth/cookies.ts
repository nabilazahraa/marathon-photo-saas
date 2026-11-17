import { isLoopback } from "./cognito-config.ts";

export function authCookiePolicy(env: Record<string, string | undefined> = process.env) {
  let localHttp = false;
  try {
    const url = new URL(env.MARATHON_WEB_ORIGIN ?? "");
    localHttp = env.MARATHON_ENVIRONMENT === "development" && url.protocol === "http:" && isLoopback(url);
  } catch { /* Missing configuration keeps the secure defaults. */ }
  return {
    sessionName: localHttp ? "mp_session_local" : "__Host-mp_session",
    pendingName: localHttp ? "mp_signin_local" : "__Host-mp_signin",
    options: { httpOnly: true, secure: !localHttp, sameSite: "lax", path: "/" } as const,
  };
}
