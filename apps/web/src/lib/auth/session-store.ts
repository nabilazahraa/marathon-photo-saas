import { createHash, randomBytes } from "node:crypto";

/**
 * Server-side staff sessions. The browser receives only a random opaque id in an httpOnly
 * cookie; access tokens stay in this store. Ids are stored hashed so a store dump cannot
 * be replayed as cookies.
 *
 * The default memory backend is local only. Hosted sessions inject the asynchronous,
 * encrypted DynamoDB backend; neither backend exposes tokens to the browser.
 */

export interface StaffTokens {
  accessToken: string;
  /** Verified Cognito subject (access and ID tokens agree). Never sent to the browser raw. */
  subject: string;
  /** Epoch milliseconds when the access token expires. */
  expiresAt: number;
}

export interface StaffSession extends StaffTokens {
  createdAt: number;
}

export const OPAQUE_ID = /^[A-Za-z0-9_-]{43}$/;
export const SESSION_MAX_AGE_MS = 8 * 60 * 60 * 1000;
export const PENDING_MAX_AGE_MS = 10 * 60 * 1000;

export function digest(id: string): string {
  return createHash("sha256").update(id).digest("hex");
}

export function newOpaqueId(): string {
  return randomBytes(32).toString("base64url");
}

export interface AsyncExpiringStore<T> {
  put(value: T, expiresAt: number): Promise<string>;
  get(id: string | undefined): Promise<T | null>;
  take(id: string | undefined): Promise<T | null>;
  delete(id: string | undefined): Promise<void>;
}

export interface StaffSessionStore {
  create(tokens: StaffTokens): Promise<{ id: string; maxAgeSeconds: number } | null>;
  get(id: string | undefined): Promise<StaffSession | null>;
  destroy(id: string | undefined): Promise<void>;
}

export class ExpiringStore<T> implements AsyncExpiringStore<T> {
  readonly #entries = new Map<string, { value: T; expiresAt: number }>();
  readonly #now: () => number;

  constructor(now: () => number = Date.now) {
    this.#now = now;
  }

  async put(value: T, expiresAt: number): Promise<string> {
    this.#sweep();
    const id = newOpaqueId();
    this.#entries.set(digest(id), { value, expiresAt });
    return id;
  }

  async get(id: string | undefined): Promise<T | null> {
    if (!id || !OPAQUE_ID.test(id)) return null;
    const key = digest(id);
    const entry = this.#entries.get(key);
    if (!entry) return null;
    if (entry.expiresAt <= this.#now()) {
      this.#entries.delete(key);
      return null;
    }
    return entry.value;
  }

  /** Read once: the entry is removed whether or not it was still valid. */
  async take(id: string | undefined): Promise<T | null> {
    if (!id || !OPAQUE_ID.test(id)) return null;
    const key = digest(id);
    const entry = this.#entries.get(key);
    this.#entries.delete(key);
    return entry && entry.expiresAt > this.#now() ? entry.value : null;
  }

  async delete(id: string | undefined): Promise<void> {
    if (id && OPAQUE_ID.test(id)) this.#entries.delete(digest(id));
  }

  get size(): number {
    return this.#entries.size;
  }

  #sweep(): void {
    const now = this.#now();
    for (const [key, entry] of this.#entries) {
      if (entry.expiresAt <= now) this.#entries.delete(key);
    }
  }
}

export class SessionStore implements StaffSessionStore {
  readonly #store: AsyncExpiringStore<StaffSession>;
  readonly #now: () => number;

  constructor(now: () => number = Date.now, backend?: AsyncExpiringStore<StaffSession>) {
    this.#now = now;
    this.#store = backend ?? new ExpiringStore<StaffSession>(now);
  }

  /** Returns the opaque cookie value and its lifetime, or null for unusable tokens. */
  async create(tokens: StaffTokens): Promise<{ id: string; maxAgeSeconds: number } | null> {
    const now = this.#now();
    if (!tokens.accessToken || !tokens.subject || !Number.isFinite(tokens.expiresAt) || tokens.expiresAt - now < 1000) return null;
    const expiresAt = Math.min(tokens.expiresAt, now + SESSION_MAX_AGE_MS);
    const id = await this.#store.put({ ...tokens, expiresAt, createdAt: now }, expiresAt);
    return { id, maxAgeSeconds: Math.floor((expiresAt - now) / 1000) };
  }

  get(id: string | undefined): Promise<StaffSession | null> {
    return this.#store.get(id);
  }

  async destroy(id: string | undefined): Promise<void> {
    await this.#store.delete(id);
  }
}
