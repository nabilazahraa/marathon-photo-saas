/**
 * Server-side API client. Runs only inside the Next.js server: the access token is
 * attached here and never reaches the browser. Error details from the API are reduced to
 * status and code; bodies, URLs and tokens are never logged or rethrown.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string) {
    super(`API request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export type FetchLike = (input: string, init: RequestInit) => Promise<Response>;

export interface ApiClientOptions {
  baseUrl: string;
  token?: string;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
}

export type Query = Record<string, string | number | undefined | null>;

export interface SendOptions {
  /** Query values, encoded by the client. A path never carries its own query string. */
  query?: Query;
  body?: unknown;
  /** Raw body (CSV or image bytes) with its declared content type. */
  raw?: { data: BodyInit; contentType: string };
}

export interface ApiClient {
  get<T>(path: string, query?: Query): Promise<T>;
  send<T>(method: "POST" | "PUT" | "PATCH" | "DELETE", path: string, options?: SendOptions): Promise<T>;
  getBinary(path: string, query?: Query): Promise<Response>;
}

// Underscore is needed for enum path segments such as variants/watermarked_preview.
const PATH = /^\/v1\/[A-Za-z0-9_\-/]+$/;

export function createApiClient(options: ApiClientOptions): ApiClient {
  const fetchImpl = options.fetchImpl ?? fetch;
  const base = options.baseUrl.replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 10_000;

  function url(path: string, query?: Query): string {
    if (!PATH.test(path) || path.includes("//") || path.includes("..")) {
      throw new Error("Refusing to call a malformed API path");
    }
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query ?? {})) {
      if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
    }
    const search = params.toString();
    return `${base}${path}${search ? `?${search}` : ""}`;
  }

  async function call(path: string, init: RequestInit, query?: Query): Promise<Response> {
    const headers = new Headers(init.headers);
    if (options.token) headers.set("Authorization", `Bearer ${options.token}`);
    const target = url(path, query);
    let response: Response;
    try {
      response = await fetchImpl(target, {
        ...init,
        headers,
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      throw new ApiError(503, "api_unreachable");
    }
    if (!response.ok) throw new ApiError(response.status, await problemCode(response));
    return response;
  }

  async function json<T>(response: Response): Promise<T> {
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  return {
    async get<T>(path: string, query?: Query) {
      return json<T>(await call(path, { method: "GET", headers: { Accept: "application/json" } }, query));
    },
    async send<T>(method: "POST" | "PUT" | "PATCH" | "DELETE", path: string, opts: SendOptions = {}) {
      const headers: Record<string, string> = { Accept: "application/json" };
      let body: BodyInit | undefined;
      if (opts.raw) {
        headers["Content-Type"] = opts.raw.contentType;
        body = opts.raw.data;
      } else if (opts.body !== undefined) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(opts.body);
      }
      return json<T>(await call(path, { method, headers, body }, opts.query));
    },
    async getBinary(path: string, query?: Query) {
      return call(path, { method: "GET" }, query);
    },
  };
}

async function problemCode(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "code" in body) {
      const code = (body as { code: unknown }).code;
      if (typeof code === "string" && /^[a-z_]{1,64}$/.test(code)) return code;
    }
  } catch {
    // Non-JSON error bodies are ignored; only the status is kept.
  }
  return "unknown_error";
}

/** Fixed, user-safe messages. Nothing from the response body is shown. */
export function describeError(error: unknown, conflict = "That conflicts with existing data."): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Try again.";
  switch (error.status) {
    case 400:
    case 422:
      return "Some values are invalid. Check the form and try again.";
    case 401:
      return "Your session has ended. Sign in again.";
    case 403:
      return "You don't have permission to do that.";
    case 404:
      return "Not found, or not available to you.";
    case 409:
      return conflict;
    case 413:
      return "The file is too large.";
    case 415:
      return "That file type is not supported.";
    case 503:
      return "This service is not available right now.";
    default:
      return "Something went wrong. Try again.";
  }
}
