import { runtimeOriginInputs } from '../lib/runtime-origin';
try {
  const stage = process.argv[3] ?? 'stage2';
  if (process.argv.length < 3 || process.argv.length > 4 || !['stage1', 'stage2'].includes(stage)) throw new Error('One exact origin and valid stage required');
  process.stdout.write(JSON.stringify(runtimeOriginInputs(process.argv[2]!, stage as 'stage1' | 'stage2'), null, 2) + '\n');
} catch {
  process.stderr.write('Invalid runtime origin\n');
  process.exitCode = 1;
}
