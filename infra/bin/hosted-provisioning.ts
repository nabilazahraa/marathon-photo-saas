import { readFileSync } from 'node:fs';
import { hostedProvisioningPolicies } from '../lib/hosted-provisioning';
try {
  if (process.argv.length !== 3) throw new Error('Reviewed scope JSON required');
  process.stdout.write(JSON.stringify(hostedProvisioningPolicies(JSON.parse(readFileSync(process.argv[2]!, 'utf8'))), null, 2) + '\n');
} catch {
  process.stderr.write('Invalid hosting provisioning scope\n'); process.exitCode = 1;
}
