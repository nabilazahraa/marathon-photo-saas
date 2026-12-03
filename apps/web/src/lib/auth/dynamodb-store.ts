import "server-only";
import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { DeleteItemCommand, DynamoDBClient, GetItemCommand, PutItemCommand, type AttributeValue } from "@aws-sdk/client-dynamodb";
import { DecryptCommand, GenerateDataKeyCommand, KMSClient } from "@aws-sdk/client-kms";
import { digest, newOpaqueId, OPAQUE_ID, SESSION_MAX_AGE_MS, type AsyncExpiringStore } from "./session-store.ts";

export class SessionStoreUnavailable extends Error {
  constructor() { super("Authentication session store unavailable"); }
}

export interface SharedSessionConfig { table: string; keyArn: string }
export function sharedSessionConfig(env: Record<string, string | undefined>): SharedSessionConfig | null {
  if (env.MARATHON_ENVIRONMENT !== "development" || env.MARATHON_WEB_SESSION_STORE !== "dynamodb" ||
      env.MARATHON_WEB_SESSION_TABLE !== "marathon-photo-dev-web-auth" ||
      !/^arn:aws:kms:us-east-1:[0-9]{12}:key\/[a-f0-9-]{36}$/.test(env.MARATHON_WEB_SESSION_KEY_ARN ?? "") ||
      env.AWS_ENDPOINT_URL || env.AWS_ENDPOINT_URL_DYNAMODB || env.AWS_ENDPOINT_URL_KMS) return null;
  return { table: env.MARATHON_WEB_SESSION_TABLE, keyArn: env.MARATHON_WEB_SESSION_KEY_ARN! };
}

export interface SessionAwsClients {
  dynamo: Pick<DynamoDBClient, "send">;
  kms: Pick<KMSClient, "send">;
}

export function sessionAwsClients(): SessionAwsClients {
  const config = { region: "us-east-1", maxAttempts: 2, ignoreConfiguredEndpointUrls: true };
  return { dynamo: new DynamoDBClient(config), kms: new KMSClient(config) };
}

/** No plaintext cache: deletion is visible to every SSR instance on its next read.
 * TTL is cleanup only. The authenticated expiry is enforced before returning data.
 * Each immutable item has its own AES-GCM key, wrapped by the scoped KMS key.
 */
export class DynamoExpiringStore<T> implements AsyncExpiringStore<T> {
  readonly #config: SharedSessionConfig;
  readonly #clients: SessionAwsClients;
  readonly #namespace: "session" | "pending";
  readonly #now: () => number;

  constructor(config: SharedSessionConfig, namespace: "session" | "pending", clients: SessionAwsClients, now = Date.now) {
    this.#config = config; this.#namespace = namespace; this.#clients = clients; this.#now = now;
  }

  #key(id: string | undefined): string | null {
    return id && OPAQUE_ID.test(id) ? `${this.#namespace}#${digest(id)}` : null;
  }
  #context(pk: string, expires: number) {
    return { scope: this.#config.table, record: pk, expires: String(expires) };
  }

  async put(value: T, expiresAt: number): Promise<string> {
    let key: Buffer | undefined;
    let plaintext: Buffer | undefined;
    try {
      if (!Number.isSafeInteger(expiresAt) || expiresAt <= this.#now() || expiresAt > this.#now() + SESSION_MAX_AGE_MS) throw new SessionStoreUnavailable();
      const id = newOpaqueId(); const pk = this.#key(id)!;
      const context = this.#context(pk, expiresAt);
      const data = await this.#clients.kms.send(new GenerateDataKeyCommand({ KeyId: this.#config.keyArn, KeySpec: "AES_256", EncryptionContext: context }));
      if (!data.Plaintext || data.Plaintext.length !== 32 || !data.CiphertextBlob) throw new SessionStoreUnavailable();
      key = Buffer.from(data.Plaintext); data.Plaintext.fill(0);
      const iv = randomBytes(12);
      const cipher = createCipheriv("aes-256-gcm", key, iv);
      cipher.setAAD(Buffer.from(JSON.stringify(context)));
      plaintext = Buffer.from(JSON.stringify(value));
      if (plaintext.length > 32 * 1024) throw new SessionStoreUnavailable();
      const ciphertext = Buffer.concat([cipher.update(plaintext), cipher.final()]);
      await this.#clients.dynamo.send(new PutItemCommand({
        TableName: this.#config.table, ConditionExpression: "attribute_not_exists(pk)",
        Item: { pk: { S: pk }, expiresAt: { N: String(expiresAt) }, ttl: { N: String(Math.ceil(expiresAt / 1000)) },
          ciphertext: { B: ciphertext }, wrappedKey: { B: data.CiphertextBlob }, iv: { B: iv }, tag: { B: cipher.getAuthTag() } },
      }));
      return id;
    } catch { throw new SessionStoreUnavailable(); }
    finally { key?.fill(0); plaintext?.fill(0); }
  }

  async #open(pk: string, item: Record<string, AttributeValue> | undefined): Promise<T | null> {
    let key: Buffer | undefined;
    let plaintext: Buffer | undefined;
    try {
      if (!item) return null;
      const expiresAt = Number(item.expiresAt?.N);
      if (item.pk?.S !== pk || !Number.isSafeInteger(expiresAt)) throw new SessionStoreUnavailable();
      if (expiresAt <= this.#now()) return null;
      if (!item.wrappedKey?.B || !item.ciphertext?.B || item.ciphertext.B.length > 32 * 1024 || item.iv?.B?.length !== 12 || item.tag?.B?.length !== 16) throw new SessionStoreUnavailable();
      const context = this.#context(pk, expiresAt);
      const data = await this.#clients.kms.send(new DecryptCommand({ KeyId: this.#config.keyArn, CiphertextBlob: item.wrappedKey.B, EncryptionContext: context }));
      if (!data.Plaintext || data.Plaintext.length !== 32) throw new SessionStoreUnavailable();
      key = Buffer.from(data.Plaintext); data.Plaintext.fill(0);
      const decipher = createDecipheriv("aes-256-gcm", key, item.iv.B);
      decipher.setAAD(Buffer.from(JSON.stringify(context))); decipher.setAuthTag(Buffer.from(item.tag.B));
      plaintext = Buffer.concat([decipher.update(item.ciphertext.B), decipher.final()]);
      // Expiry is rechecked after network/decryption latency.
      return expiresAt > this.#now() ? JSON.parse(plaintext.toString("utf8")) as T : null;
    } catch { throw new SessionStoreUnavailable(); }
    finally { key?.fill(0); plaintext?.fill(0); }
  }

  async get(id: string | undefined): Promise<T | null> {
    const pk = this.#key(id); if (!pk) return null;
    try {
      const result = await this.#clients.dynamo.send(new GetItemCommand({ TableName: this.#config.table, Key: { pk: { S: pk } }, ConsistentRead: true }));
      return await this.#open(pk, result.Item);
    } catch { throw new SessionStoreUnavailable(); }
  }

  async take(id: string | undefined): Promise<T | null> {
    const pk = this.#key(id); if (!pk) return null;
    try {
      const result = await this.#clients.dynamo.send(new DeleteItemCommand({ TableName: this.#config.table, Key: { pk: { S: pk } }, ReturnValues: "ALL_OLD" }));
      return await this.#open(pk, result.Attributes);
    } catch { throw new SessionStoreUnavailable(); }
  }

  async delete(id: string | undefined): Promise<void> {
    const pk = this.#key(id); if (!pk) return;
    try { await this.#clients.dynamo.send(new DeleteItemCommand({ TableName: this.#config.table, Key: { pk: { S: pk } } })); }
    catch { throw new SessionStoreUnavailable(); }
  }
}
