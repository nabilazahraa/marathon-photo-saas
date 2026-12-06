import "server-only";
import { GetSecretValueCommand, SecretsManagerClient, type GetSecretValueCommandOutput } from "@aws-sdk/client-secrets-manager";
import type { CognitoConfig } from "./cognito-config.ts";

type SecretReader = (command: GetSecretValueCommand) => Promise<GetSecretValueCommandOutput>;

/** Called only for an OAuth token exchange, never at import/build or page render.
 * No plaintext cache or process.env assignment; rotate with AWSCURRENT.
 */
export async function cognitoClientSecret(config: CognitoConfig, read?: SecretReader): Promise<string | undefined> {
  if (!config.clientSecretArn) return config.clientSecret;
  try {
    if (config.clientSecret || !/^arn:aws:secretsmanager:us-east-1:[0-9]{12}:secret:marathon-photo\/dev\/cognito-web-client-[A-Za-z0-9]{6}$/.test(config.clientSecretArn)) throw new Error();
    const client = read ? undefined : new SecretsManagerClient({ region: "us-east-1", maxAttempts: 2, ignoreConfiguredEndpointUrls: true });
    const command = new GetSecretValueCommand({ SecretId: config.clientSecretArn, VersionStage: "AWSCURRENT" });
    const value = await (read ? read(command) : client!.send(command, { abortSignal: AbortSignal.timeout(5_000) }));
    if (value.ARN !== config.clientSecretArn || !value.VersionStages?.includes("AWSCURRENT") ||
        typeof value.SecretString !== "string" || value.SecretString.length > 8_192) throw new Error();
    const secret: unknown = JSON.parse(value.SecretString);
    if (!secret || typeof secret !== "object" || Array.isArray(secret)) throw new Error();
    const fields = secret as Record<string, unknown>;
    if (Object.keys(fields).sort().join(",") !== "clientId,clientSecret" || fields.clientId !== config.clientId ||
        typeof fields.clientSecret !== "string" || !fields.clientSecret || fields.clientSecret.length > 4_096 ||
        fields.clientSecret !== fields.clientSecret.trim() || /[\x00-\x1f\x7f]/.test(fields.clientSecret)) throw new Error();
    return fields.clientSecret;
  } catch {
    // Provider exception text/secret payloads must never become diagnostics.
    throw new Error("Authentication secret unavailable");
  }
}
