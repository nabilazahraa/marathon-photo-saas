import { readConfig } from "./config.ts";

/**
 * P5-012: the website relays the PayFast simulation's two form posts to the API.
 *
 * The hosted website is built without its runtime settings, so its form-action rule cannot
 * name the API's address. Instead the runner's browser posts the gateway form to this site
 * (allowed by form-action 'self'), and this server forwards the form, and nothing else (no
 * cookie, no header but its type), to the API's pretend PayFast, then returns its answer:
 * the page, or the 303 back to this site's return page. The page's strict content security
 * policy is set by next.config.ts for these paths (a header set there wins over one returned
 * here). MARATHON_WEB_ORIGIN must be the same address as the API's allowed origin, or every
 * 303 is refused with 502. A real gateway has a fixed address,
 * which can be allowed when the site is built; this relay is for the simulation only.
 *
 * It exists only on a development stack, for these two paths; the API's own routes answer
 * 404 unless the simulation is the active payment adapter.
 */
export const SIMULATOR_PATHS: ReadonlySet<string> = new Set(["Ecommerce/api/Transaction/PostTransaction", "decision"]);
const MAX_BODY_BYTES = 16384;
const PASSED_HEADERS = ["content-type", "content-security-policy", "location"] as const;

function plain(status: number, text: string): Response {
  return new Response(text, { status, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" } });
}

async function boundedBody(request: Request): Promise<Uint8Array<ArrayBuffer> | null> {
  const declared = request.headers.get("content-length");
  if (declared !== null && (!/^[0-9]{1,6}$/.test(declared) || Number(declared) > MAX_BODY_BYTES)) return null;
  const reader = request.body?.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  if (reader) {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_BODY_BYTES) {
        await reader.cancel().catch(() => undefined);
        return null;
      }
      chunks.push(value);
    }
  }
  const body = new Uint8Array(new ArrayBuffer(size));
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

export async function relaySimulatorPost(
  request: Request,
  path: string[],
  env: Record<string, string | undefined>,
  fetcher: typeof fetch,
): Promise<Response> {
  const joined = path.join("/");
  const config = readConfig(env);
  if (env.MARATHON_ENVIRONMENT !== "development" || !SIMULATOR_PATHS.has(joined) || !config.apiBaseUrl) {
    return plain(404, "Not found");
  }
  const type = (request.headers.get("content-type") ?? "").split(";", 1)[0]!.trim().toLowerCase();
  if (type !== "application/x-www-form-urlencoded") return plain(415, "Unsupported form");
  const body = await boundedBody(request);
  if (body === null) return plain(413, "Form too large");
  let upstream: Response;
  try {
    upstream = await fetcher(`${new URL(config.apiBaseUrl).origin}/v1/payment-simulator/${joined}`, {
      method: "POST",
      body,
      headers: { "content-type": "application/x-www-form-urlencoded" },
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return plain(502, "The payment simulation is not reachable. Try again.");
  }
  const headers = new Headers({ "cache-control": "no-store" });
  for (const name of PASSED_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  // The simulation only ever sends the browser back to this site.
  const location = headers.get("location");
  if (location !== null) {
    let ours = false;
    try {
      ours = config.webOrigin !== null && new URL(location).origin === config.webOrigin;
    } catch {
      ours = false;
    }
    if (!ours) return plain(502, "The payment simulation answered unexpectedly.");
  }
  const empty = upstream.status === 204 || upstream.status === 205 || upstream.status === 304;
  return new Response(empty ? null : await upstream.arrayBuffer(), { status: upstream.status, headers });
}
