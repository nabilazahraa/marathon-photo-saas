import { createHash, randomBytes } from "node:crypto";

/**
 * Server-side staff sessions. The browser receives only a random opaque id in an httpOnly
 * cookie; access tokens stay in this store. Ids are stored hashed so a store dump cannot
 * be replayed as cookies.
 *
 * Local single-process development only. Deployed sign-in stays disabled until a shared
 * store supports TTLs, atomic consume, revocation and server-side token protection.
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

const ID = /^[A-Za-z0-9_-]{43}$/;
export const SESSION_MAX_AGE_MS = 8 * 60 * 60 * 1000;
export const PENDING_MAX_AGE_MS = 10 * 60 * 1000;

function digest(id: string): string {
  return createHash("sha256").update(id).digest("hex");
}

export function newOpaqueId(): string {
  return randomBytes(32).toString("base64url");
}

export class ExpiringStore<T> {
  readonly #entries = new Map<string, { value: T; expiresAt: number }>();
  readonly #now: () => number;

  constructor(now: () => number = Date.now) {
    this.#now = now;
  }

  put(value: T, expiresAt: number): string {
    this.#sweep();
    const id = newOpaqueId();
    this.#entries.set(digest(id), { value, expiresAt });
    return id;
  }

  get(id: string | undefined): T | null {
    if (!id || !ID.test(id)) return null;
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
  take(id: string | undefined): T | null {
    const value = this.get(id);
    if (id && ID.test(id)) this.#entries.delete(digest(id));
    return value;
  }

  delete(id: string | undefined): void {
    if (id && ID.test(id)) this.#entries.delete(digest(id));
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

export class SessionStore {
  readonly #store: ExpiringStore<StaffSession>;
  readonly #now: () => number;

  constructor(now: () => number = Date.now) {
    this.#now = now;
    this.#store = new ExpiringStore<StaffSession>(now);
  }

  /** Returns the opaque cookie value and its lifetime, or null for unusable tokens. */
  create(tokens: StaffTokens): { id: string; maxAgeSeconds: number } | null {
    const now = this.#now();
    if (!tokens.accessToken || !tokens.subject || !Number.isFinite(tokens.expiresAt) || tokens.expiresAt - now < 1000) return null;
    const expiresAt = Math.min(tokens.expiresAt, now + SESSION_MAX_AGE_MS);
    const id = this.#store.put({ ...tokens, createdAt: now }, expiresAt);
    return { id, maxAgeSeconds: Math.floor((expiresAt - now) / 1000) };
  }

  get(id: string | undefined): StaffSession | null {
    return this.#store.get(id);
  }

  destroy(id: string | undefined): void {
    this.#store.delete(id);
  }
}
