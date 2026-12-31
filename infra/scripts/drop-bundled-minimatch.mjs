// P6-062: aws-cdk-lib ships its own copies of these packages inside its tarball, and no release has
// copies without npm advisories yet. npm cannot override bundled packages, so after every install
// the bundled copies are deleted and Node finds the patched ones in infra/node_modules instead.
// test/bundled-minimatch.test.ts checks the result. Remove both, and the minimatch dependency,
// once an aws-cdk-lib release passes `npm audit` by itself.
import { existsSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = new URL("../node_modules/", import.meta.url);
const names = ["minimatch", "brace-expansion", "@isaacs/nonrecursive-glob-match"];
for (const name of names) {
  if (!existsSync(new URL(`${name}/package.json`, root))) throw new Error(`${name} is not installed in infra/node_modules`);
}
for (const name of names) rmSync(fileURLToPath(new URL(`aws-cdk-lib/node_modules/${name}`, root)), { recursive: true, force: true });
