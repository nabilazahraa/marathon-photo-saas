/** Run: node --conditions=react-server tests/browser/serve.ts. Loopback + synthetic only. */
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { harness } from "../fakes/fake-upload.ts";
import { parseUploadCommand } from "../../src/server/upload-control.ts";
const require = createRequire(import.meta.url);
const { webpack } = require("next/dist/compiled/webpack/webpack");
const directory = fileURLToPath(new URL(".", import.meta.url));
await new Promise<void>((resolve, reject) => {
  const compiler = webpack({ mode: "development", devtool: false, entry: `${directory}/entry.tsx`, output: { path: `${directory}/.generated`, filename: "fixture.js" }, resolve: { extensions: [".tsx", ".ts", ".js"] }, module: { rules: [{ test: /\.tsx?$/, exclude: /node_modules/, use: `${directory}/transpile.cjs` }] } });
  compiler.run((error: Error | null, stats: { hasErrors(): boolean; toString(): string }) => { compiler.close(() => {}); if (error || stats.hasErrors()) reject(new Error(error?.message ?? stats.toString())); else resolve(); });
});
const h = harness();
const server = createServer(async (request, response) => {
  response.setHeader("Cache-Control", "no-store");
  try {
    if (request.method === "POST") {
      if (request.url?.startsWith("/fixture/")) {
        if (request.url.endsWith("close")) h.setOpen(false);
        if (request.url.endsWith("open")) h.setOpen(true);
        if (request.url.endsWith("outcomes")) for (const [index, s] of [...h.sessions.values()].entries()) { s.validationStatus = (["accepted", "duplicate", "rejected"] as const)[index % 3]!; s.validationErrorCode = s.validationStatus === "rejected" ? "invalid_image" : s.validationStatus === "duplicate" ? "duplicate" : null; const b = h.batches.get(s.uploadBatchId)!; b.originalCount = 1; b.duplicateCount = 1; b.rejectedCount = 1; b.validationPendingCount = 0; }
        response.end("{}"); return;
      }
      let body = "";
      for await (const chunk of request) { body += chunk; if (body.length > 4096) throw new Error("Fixture request limit"); }
      const value = await h.api(parseUploadCommand(JSON.parse(body)));
      response.setHeader("Content-Type", "application/json"); response.end(JSON.stringify(value)); return;
    }
    if (request.url === "/fixture.js") { response.setHeader("Content-Type", "text/javascript"); response.end(await readFile(`${directory}/.generated/fixture.js`)); return; }
    if (request.url === "/style.css") { response.setHeader("Content-Type", "text/css"); response.end(await readFile(new URL("../../src/app/globals.css", import.meta.url))); return; }
    response.setHeader("Content-Type", "text/html");
    if (request.url === "/mobile") { response.end('<!doctype html><html><head><title>P3-016 mobile fixture</title></head><body style="margin:0;background:#ddd"><iframe title="390 pixel upload view" src="/" style="width:390px;height:1000px;border:0"></iframe></body></html>'); return; }
    response.end('<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>P3-016 offline fixture</title><link rel="stylesheet" href="/style.css"></head><body><div id="root"></div><script src="/fixture.js"></script></body></html>');
  } catch { response.statusCode = 409; response.setHeader("Content-Type", "application/json"); response.end('{"error":"conflict"}'); }
});
server.listen(4273, "127.0.0.1", () => process.stdout.write("Offline P3-016 browser fixture: http://127.0.0.1:4273\n"));
process.on("SIGINT", () => server.close());
