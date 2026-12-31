import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import test from "node:test";

// P6-062: npm audit reads only the lockfile, so this checks what is really installed and loaded.
const root = join(__dirname, "../..");
const cdk = join(root, "node_modules/aws-cdk-lib");
const lock = JSON.parse(readFileSync(join(root, "package-lock.json"), "utf8")) as { packages: Record<string, { version: string }> };

for (const name of ["minimatch", "brace-expansion", "@isaacs/nonrecursive-glob-match"]) {
  test(`P6-062 aws-cdk-lib uses the patched ${name}, not its bundled copy`, () => {
    assert.equal(existsSync(join(cdk, "node_modules", name)), false, "bundled copy present: run npm ci without --ignore-scripts");
    assert.equal(lock.packages[`node_modules/aws-cdk-lib/node_modules/${name}`], undefined);
    const installed = JSON.parse(readFileSync(join(root, "node_modules", name, "package.json"), "utf8")) as { version: string };
    assert.equal(installed.version, lock.packages[`node_modules/${name}`]?.version);
  });
}

test("P6-062 aws-cdk-lib resolves minimatch from infra/node_modules", () => {
  const found = createRequire(join(cdk, "package.json")).resolve("minimatch");
  assert.ok(found.startsWith(join(root, "node_modules", "minimatch")), found);
});
