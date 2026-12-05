// Amplify exposes build variables separately from SSR runtime variables. Emit only
// the explicit server configuration required by this application. Never dump env.
// This runs only in an authorized Amplify build, not during local next build.
import { writeFileSync } from "node:fs";
import { readCognitoConfig } from "../apps/web/src/lib/auth/cognito-config.ts";

try {
  if (process.argv[2] !== "--amplify-build" || !/^d[a-z0-9]{1,19}$/.test(process.env.AWS_APP_ID ?? "") ||
      process.env.MARATHON_COGNITO_CLIENT_SECRET ||
      process.env.MARATHON_WEB_SESSION_STORE !== "dynamodb" || !readCognitoConfig()) throw new Error();
  const names = ["MARATHON_ENVIRONMENT", "MARATHON_WEB_SESSION_STORE", "MARATHON_WEB_SESSION_TABLE",
    "MARATHON_WEB_SESSION_KEY_ARN", "MARATHON_WEB_ORIGIN", "MARATHON_API_BASE_URL", "MARATHON_COGNITO_ISSUER",
    "MARATHON_COGNITO_CLIENT_ID", "MARATHON_COGNITO_DOMAIN", "MARATHON_COGNITO_CLIENT_SECRET_ARN"];
  const content = names.filter(name => process.env[name] !== undefined)
    .map(name => `${name}=${JSON.stringify(process.env[name])}`).join("\n") + "\n";
  // Never overwrite a supplied environment file; no credentials or values logged.
  writeFileSync(new URL("../apps/web/.env.production", import.meta.url), content, { flag: "wx", mode: 0o600 });
} catch {
  process.stderr.write("Amplify SSR runtime configuration unavailable\n"); process.exitCode = 1;
}
