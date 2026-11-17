import "server-only";

export interface CognitoConfig {
  issuer: string;
  clientId: string;
  clientSecret?: string;
  domain: string;
  webOrigin: string;
}

export function isLoopback(url: URL): boolean {
  return ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
}

/** Local, single-process sessions are deliberately unavailable in deployed environments. */
export function readCognitoConfig(
  env: Record<string, string | undefined> = process.env,
): CognitoConfig | null {
  try {
    if (env.MARATHON_ENVIRONMENT !== "development" || env.MARATHON_WEB_SESSION_STORE !== "memory-local") return null;
    const web = new URL(env.MARATHON_WEB_ORIGIN ?? "");
    const api = new URL(env.MARATHON_API_BASE_URL ?? "");
    for (const url of [web, api]) {
      if (!isLoopback(url) || !["http:", "https:"].includes(url.protocol) ||
          url.username || url.password || url.search || url.hash || url.pathname !== "/") return null;
    }
    const issuer = env.MARATHON_COGNITO_ISSUER?.replace(/\/$/, "") ?? "";
    if (!/^https:\/\/cognito-idp\.us-east-1\.amazonaws\.com\/us-east-1_[A-Za-z0-9]+$/.test(issuer)) return null;
    const domain = new URL(env.MARATHON_COGNITO_DOMAIN ?? "");
    if (domain.protocol !== "https:" || domain.username || domain.password || domain.port ||
        domain.pathname !== "/" || domain.search || domain.hash) return null;
    const clientId = env.MARATHON_COGNITO_CLIENT_ID ?? "";
    if (!/^[A-Za-z0-9]+$/.test(clientId)) return null;
    return { issuer, domain: domain.origin, clientId,
      clientSecret: env.MARATHON_COGNITO_CLIENT_SECRET || undefined, webOrigin: web.origin };
  } catch {
    return null;
  }
}
