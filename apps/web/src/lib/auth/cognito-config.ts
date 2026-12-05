import "server-only";
import { sharedSessionConfig } from "./dynamodb-store.ts";

export interface CognitoConfig {
  issuer: string;
  clientId: string;
  clientSecret?: string;
  clientSecretArn?: string;
  domain: string;
  webOrigin: string;
}

export function isLoopback(url: URL): boolean {
  return ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
}

/** Hosted sign-in requires the encrypted shared store; memory remains loopback-only. */
export function readCognitoConfig(
  env: Record<string, string | undefined> = process.env,
): CognitoConfig | null {
  try {
    if (env.MARATHON_ENVIRONMENT !== "development") return null;
    const local = env.MARATHON_WEB_SESSION_STORE === "memory-local";
    if (!local && !sharedSessionConfig(env)) return null;
    const web = new URL(env.MARATHON_WEB_ORIGIN ?? "");
    const api = new URL(env.MARATHON_API_BASE_URL ?? "");
    for (const url of [web, api]) {
      // Stage1 keeps the browser/session server on the approved loopback origin.
      // Only its server-side API target may use the generated regional HTTPS API.
      const localGateway = url === api && web.origin === "http://localhost:3000" &&
        /^https:\/\/[a-z0-9]{10}\.execute-api\.us-east-1\.amazonaws\.com$/.test(env.MARATHON_API_BASE_URL ?? "");
      if ((local ? (!isLoopback(url) || !["http:", "https:"].includes(url.protocol)) && !localGateway :
          url.protocol !== "https:" || isLoopback(url) || !url.hostname.includes(".") ||
          url.origin !== (url === web ? env.MARATHON_WEB_ORIGIN : env.MARATHON_API_BASE_URL)) ||
          url.username || url.password || url.search || url.hash || url.pathname !== "/") return null;
    }
    const issuer = env.MARATHON_COGNITO_ISSUER?.replace(/\/$/, "") ?? "";
    if (!/^https:\/\/cognito-idp\.us-east-1\.amazonaws\.com\/us-east-1_[A-Za-z0-9]+$/.test(issuer)) return null;
    const domain = new URL(env.MARATHON_COGNITO_DOMAIN ?? "");
    if (domain.protocol !== "https:" || domain.username || domain.password || domain.port ||
        domain.pathname !== "/" || domain.search || domain.hash) return null;
    const clientId = env.MARATHON_COGNITO_CLIENT_ID ?? "";
    if (!/^[A-Za-z0-9]+$/.test(clientId)) return null;
    const clientSecretArn = env.MARATHON_COGNITO_CLIENT_SECRET_ARN;
    if (!local && (env.MARATHON_COGNITO_CLIENT_SECRET ||
        !/^arn:aws:secretsmanager:us-east-1:[0-9]{12}:secret:marathon-photo\/dev\/cognito-web-client-[A-Za-z0-9]{6}$/.test(clientSecretArn ?? "") ||
        clientSecretArn!.split(":")[4] !== env.MARATHON_WEB_SESSION_KEY_ARN?.split(":")[4] ||
        env.AWS_ENDPOINT_URL || env.AWS_ENDPOINT_URL_SECRETS_MANAGER)) return null;
    if (local && clientSecretArn) return null;
    return { issuer, domain: domain.origin, clientId,
      clientSecret: local ? env.MARATHON_COGNITO_CLIENT_SECRET || undefined : undefined,
      clientSecretArn: local ? undefined : clientSecretArn, webOrigin: web.origin };
  } catch {
    return null;
  }
}
