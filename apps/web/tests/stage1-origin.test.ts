import assert from "node:assert/strict";
import test from "node:test";
import { readCognitoConfig } from "../src/lib/auth/cognito-config.ts";
import { authCookiePolicy } from "../src/lib/auth/cookies.ts";

const env = {
  MARATHON_ENVIRONMENT: "development", MARATHON_WEB_SESSION_STORE: "memory-local",
  MARATHON_WEB_ORIGIN: "http://localhost:3000",
  MARATHON_API_BASE_URL: "https://abcdefghij.execute-api.us-east-1.amazonaws.com",
  MARATHON_COGNITO_ISSUER: "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic",
  MARATHON_COGNITO_CLIENT_ID: "syntheticclient",
  MARATHON_COGNITO_DOMAIN: "https://synthetic.auth.us-east-1.amazoncognito.com",
};

test("Stage1 localhost keeps local server sessions with the generated HTTPS API", () => {
  assert.equal(readCognitoConfig(env)?.webOrigin, "http://localhost:3000");
  assert.deepEqual(authCookiePolicy(env).options, { httpOnly: true, secure: false, sameSite: "lax", path: "/" });
  assert.ok(readCognitoConfig({ ...env, MARATHON_API_BASE_URL: "http://127.0.0.1:8000" }));
});

test("Stage1 generated API exception does not enable hosted memory sessions or ambiguous targets", () => {
  for (const origin of ["http://127.0.0.1:3000", "http://localhost:3001", "https://main.dsynthetic.amplifyapp.com"]) {
    assert.equal(readCognitoConfig({ ...env, MARATHON_WEB_ORIGIN: origin }), null);
  }
  for (const api of [
    env.MARATHON_API_BASE_URL.replace("https:", "http:"), env.MARATHON_API_BASE_URL + "/",
    env.MARATHON_API_BASE_URL + "/stage", env.MARATHON_API_BASE_URL + "?x=1",
    env.MARATHON_API_BASE_URL + "#x", env.MARATHON_API_BASE_URL + ":443",
    env.MARATHON_API_BASE_URL + ".invalid", env.MARATHON_API_BASE_URL.replace("us-east-1", "us-west-2"),
    env.MARATHON_API_BASE_URL.replace("https://", "https://u:p@"), "https://api.example.invalid",
  ]) assert.equal(readCognitoConfig({ ...env, MARATHON_API_BASE_URL: api }), null);
  assert.equal(readCognitoConfig({ ...env, MARATHON_ENVIRONMENT: "production" }), null);
  assert.equal(readCognitoConfig({ ...env, MARATHON_WEB_SESSION_STORE: "" }), null);
});
