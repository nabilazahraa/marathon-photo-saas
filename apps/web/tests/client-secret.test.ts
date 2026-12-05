import assert from "node:assert/strict";
import { test } from "node:test";
import type { GetSecretValueCommandOutput } from "@aws-sdk/client-secrets-manager";
import { cognitoClientSecret } from "../src/lib/auth/client-secret.ts";

const config = { issuer: "https://example.invalid", domain: "https://example.invalid", webOrigin: "https://example.invalid",
  clientId: "synthetic", clientSecretArn: "arn:aws:secretsmanager:us-east-1:000000000000:secret:marathon-photo/dev/cognito-web-client-AbCd12" };
const payload = (secret = "synthetic-value"): GetSecretValueCommandOutput => ({ $metadata: {}, ARN: config.clientSecretArn,
  VersionStages: ["AWSCURRENT"], SecretString: JSON.stringify({ clientId: config.clientId, clientSecret: secret }) });

test("secret retrieval binds exact ARN, current version and client; does not cache rotation", async () => {
  let calls = 0;
  const read = async (command: { input: unknown }) => {
    assert.deepEqual(command.input, { SecretId: config.clientSecretArn, VersionStage: "AWSCURRENT" });
    return payload(`synthetic-${++calls}`);
  };
  assert.equal(await cognitoClientSecret(config, read), "synthetic-1");
  assert.equal(await cognitoClientSecret(config, read), "synthetic-2");
  assert.equal(await cognitoClientSecret({ ...config, clientSecretArn: undefined, clientSecret: "synthetic-local" },
    async () => { throw new Error("must not call AWS locally"); }), "synthetic-local");
});

test("invalid provider data, resource binding and credentials fail with sanitized error", async () => {
  for (const data of [
    { ARN: config.clientSecretArn + "x" }, { VersionStages: ["AWSPREVIOUS"] }, { SecretString: undefined },
    { SecretString: "not json" }, { SecretString: "[]" }, { SecretString: "null" },
    { SecretString: JSON.stringify({ clientId: "another", clientSecret: "synthetic" }) },
    ...["", " synthetic", "synthetic\n", "x".repeat(4097)].map(clientSecret => ({ SecretString: JSON.stringify({ clientId: config.clientId, clientSecret }) })),
    { SecretString: JSON.stringify({ clientId: config.clientId, clientSecret: "synthetic", extra: "untrusted" }) },
  ]) await assert.rejects(cognitoClientSecret(config, async () => ({ ...payload(), ...data })), { message: "Authentication secret unavailable" });
  await assert.rejects(cognitoClientSecret(config, async () => { throw new Error("synthetic credentials provider payload"); }), { message: "Authentication secret unavailable" });
  for (const change of [{ clientSecret: "synthetic" }, { clientSecretArn: config.clientSecretArn.replace("us-east-1", "us-west-2") }]) {
    await assert.rejects(cognitoClientSecret({ ...config, ...change }, async () => { assert.fail("must reject before provider call"); }), { message: "Authentication secret unavailable" });
  }
});
