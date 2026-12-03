import { hostedDeliveryPolicies } from '../lib/hosted-delivery';
try {
  if (process.argv.length !== 4) throw new Error('Account and exact task ARN required');
  process.stdout.write(JSON.stringify(hostedDeliveryPolicies(process.argv[2]!, process.argv[3]!), null, 2) + '\n');
} catch {
  process.stderr.write('Invalid hosted delivery scope\n');
  process.exitCode = 1;
}
