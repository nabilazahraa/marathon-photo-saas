import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { clearUploadPlans, UPLOAD_STORAGE_PREFIX } from "../src/lib/upload-storage.ts";

class MapStorage {
  readonly items = new Map<string, string>();
  get length() { return this.items.size; }
  key(index: number) { return [...this.items.keys()][index] ?? null; }
  removeItem(key: string) { this.items.delete(key); }
}

describe("sign-out clears local upload recovery data", () => {
  it("removes every upload plan key and keeps unrelated keys", () => {
    const storage = new MapStorage();
    const org = "11111111-1111-4111-8111-111111111111";
    const event = "22222222-2222-4222-8222-222222222222";
    for (const owner of ["a".repeat(64), "b".repeat(64)]) {
      for (const suffix of ["", ":batch:file", ":history-v1"]) {
        storage.items.set(`${UPLOAD_STORAGE_PREFIX}${owner}:${org}:${event}${suffix}`, "{}");
      }
    }
    storage.items.set(`${UPLOAD_STORAGE_PREFIX}${org}:${event}`, "{}");  // Pre-scope shape.
    storage.items.set("theme", "dark");
    clearUploadPlans(storage);
    assert.deepEqual([...storage.items.keys()], ["theme"]);
  });
});
