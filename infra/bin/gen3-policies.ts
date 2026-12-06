import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { gen3ProvisioningPolicies } from '../lib/gen3-provisioning';
const [bindings, output] = process.argv.slice(2);
if (!bindings || !output) throw new Error('Usage: gen3-policies BINDINGS_JSON OUTPUT_DIRECTORY');
const b = JSON.parse(readFileSync(resolve(bindings), 'utf8').replace(/^\uFEFF/, ''));
mkdirSync(resolve(output), { recursive: true });
for (const [name, policy] of Object.entries(gen3ProvisioningPolicies(b.account, b.operatorPrincipalArn || undefined))) {
  writeFileSync(resolve(output, name + '.json'), JSON.stringify(policy, null, 2) + '\n');
}
