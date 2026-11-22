import { mkdirSync, writeFileSync } from 'node:fs';
import { bootstrapPlan } from '../lib/bootstrap-plan';

// Fixed ignored output directory; no account IDs, credentials or destinations needed.
mkdirSync('.tools/bootstrap-plan', { recursive: true });
for (const [name, value] of Object.entries(bootstrapPlan())) {
  writeFileSync(`.tools/bootstrap-plan/${name}.json`, JSON.stringify(value, null, 2) + '\n');
}
console.log('Rendered local foundation/bootstrap plans only; no AWS calls performed.');
