import { ETAG, SHA256_BASE64, UploadFailure, type UploadCommand } from "./upload-contract.ts";

export type UploadApi = <T>(command: UploadCommand, signal?: AbortSignal) => Promise<T>;
export type PutPart = (url: string, blob: Blob, signal: AbortSignal, progress: (loaded: number) => void, checksumSha256: string) => Promise<string>;

export function browserUploadApi(endpoint: string): UploadApi {
  // Endpoint is constructed from validated route IDs, never a client-supplied API path.
  return async <T>(command: UploadCommand, signal?: AbortSignal): Promise<T> => {
    try {
      const response = await fetch(endpoint, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", headers: { "Content-Type": "application/json" }, body: JSON.stringify(command), signal });
      if (!response.ok) throw new UploadFailure(response.status === 401 ? "authentication" : response.status === 403 || response.status === 404 ? "permission" : response.status === 409 ? "conflict" : response.status === 503 ? "unavailable" : "invalid");
      return await response.json() as T;
    } catch (error) {
      if (signal?.aborted) throw new DOMException("Paused", "AbortError");
      if (error instanceof UploadFailure) throw error;
      throw new UploadFailure("unavailable");
    }
  };
}

/** Direct browser-to-storage PUT. No app cookies, auth headers, logs or URL retention. */
export const putPart: PutPart = (url, blob, signal, progress, checksumSha256) => new Promise((resolve, reject) => {
  const xhr = new XMLHttpRequest();
  let settled = false;
  const finish = (error?: UploadFailure | DOMException, etag?: string) => {
    if (settled) return; settled = true;
    signal.removeEventListener("abort", abort);
    xhr.upload.onprogress = null; xhr.onload = null; xhr.onerror = null; xhr.ontimeout = null; xhr.onabort = null;
    if (error) reject(error); else resolve(etag!);
  };
  const abort = () => { xhr.abort(); finish(new DOMException("Paused", "AbortError")); };
  if (signal.aborted) { finish(new DOMException("Paused", "AbortError")); return; }
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.hash || !SHA256_BASE64.test(checksumSha256)) throw new UploadFailure("invalid");
    xhr.open("PUT", url);
    xhr.withCredentials = false;
    xhr.timeout = 120_000;
    // Only the signed checksum header (P3-024); the browser sets the signed Content-Length
    // from the slice. No application credentials or cookies; Blob slice has no MIME.
    xhr.setRequestHeader("x-amz-checksum-sha256", checksumSha256);
    xhr.upload.onprogress = e => { if (e.lengthComputable) progress(Math.min(e.loaded, blob.size)); };
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) { finish(new UploadFailure("storage")); return; }
      const etag = xhr.getResponseHeader("ETag");
      if (!etag || !ETAG.test(etag)) { finish(new UploadFailure("etag")); return; }
      finish(undefined, etag); // Preserve the provider's quotation marks exactly.
    };
    xhr.onerror = xhr.ontimeout = () => finish(new UploadFailure("storage"));
    xhr.onabort = () => finish(new DOMException("Paused", "AbortError"));
    signal.addEventListener("abort", abort, { once: true });
    xhr.send(blob);
  } catch { finish(new UploadFailure("storage")); }
});
