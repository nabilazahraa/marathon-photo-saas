/** Isolated offline fixture: never imported by the Next.js application. */
import { createRoot } from "react-dom/client";
import UploadPanel from "../../src/components/UploadPanel.tsx";
import { Brand } from "../../src/components/Brand.tsx";
import { ORG, EVENT, ETAG_VALUE } from "../fakes/fake-upload.ts";

// Controlled storage adapter: exact production XHR interface, zero external requests.
class OfflineXHR {
  upload = { onprogress: null as ((e: { lengthComputable: boolean; loaded: number }) => void) | null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;
  status = 200; withCredentials = false; timeout = 0;
  timer?: ReturnType<typeof setInterval>;
  open(method: string, url: string) { if (method !== "PUT" || new URL(url).hostname !== "storage.example.invalid") throw new Error("Offline fixture only"); }
  send(blob: Blob) { let tick = 0; this.timer = setInterval(() => { this.upload.onprogress?.({ lengthComputable: true, loaded: Math.floor(blob.size * ++tick / 20) }); if (tick === 20) { clearInterval(this.timer); this.onload?.(); } }, 150); }
  abort() { clearInterval(this.timer); this.onabort?.(); }
  getResponseHeader(name: string) { return name === "ETag" ? ETAG_VALUE : null; }
}
window.XMLHttpRequest = OfflineXHR as unknown as typeof XMLHttpRequest;
function choose() {
  const data = new DataTransfer();
  for (const [index, size] of [12, 10 * 1024 * 1024 + 3, 28].entries()) data.items.add(new File([new Uint8Array(size).fill(7)], `synthetic-${index + 1}.jpg`, { type: "image/jpeg", lastModified: 1000 }));
  const input = document.querySelector<HTMLInputElement>("#photo-files")!;
  input.files = data.files; input.dispatchEvent(new Event("change", { bubbles: true }));
}
async function fixture(action: string) { await fetch(`/fixture/${action}`, { method: "POST" }); }
createRoot(document.getElementById("root")!).render(<>
  <header className="topbar"><Brand /><span>Offline synthetic P3-016 fixture</span></header>
  <main><div className="card"><p>This fixture uses synthetic bytes and controlled storage transport. No authentication or external storage connection is made.</p><div className="upload-toolbar"><button onClick={choose}>Select 3 synthetic JPEGs</button><button onClick={() => void fixture("close")}>Simulate closed window</button><button onClick={() => void fixture("open")}>Simulate open window</button><button onClick={() => void fixture("outcomes")}>Set validation outcomes</button></div></div><h1>Synthetic Marathon <span className="badge">Published</span></h1><UploadPanel ownerScope={"a".repeat(64)} orgId={ORG} eventId={EVENT} eventName="Synthetic Marathon" initialWindowOpen={true} /></main>
</>);
