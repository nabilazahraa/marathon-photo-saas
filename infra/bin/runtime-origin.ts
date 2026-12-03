import { runtimeOriginInputs } from '../lib/runtime-origin';
try {
  if (process.argv.length !== 3) throw new Error('One exact origin required');
  process.stdout.write(JSON.stringify(runtimeOriginInputs(process.argv[2]!), null, 2) + '\n');
} catch {
  process.stderr.write('Invalid runtime origin\n');
  process.exitCode = 1;
}
