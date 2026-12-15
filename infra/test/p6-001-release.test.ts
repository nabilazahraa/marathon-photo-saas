import assert from 'node:assert/strict';
import { test } from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { App } from 'aws-cdk-lib';
import { ApplicationStack } from '../lib/application-stack';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { ProcessingStack } from '../lib/processing-stack';
import { PARTICIPANT_WEB_ORIGIN } from '../lib/p6-001-release';

// P6-001: the deployed hosted development stack runs the release templates. A default CDK
// synth must produce them exactly (CDK resource metadata aside), so a CDK deploy cannot undo
// the release (for example switch processing off or drop the login sender exception).
// The latest release of each stack: branding cleanup (on top of P6-010, P6-009 and P4-007) for
// Application and HostedRuntime, P4-012 (DetectLabels) for Processing. Main may be ahead of the
// live stacks between a merge and its deployment; each deployment needs its own production_aws decision.
const infra = resolve(__dirname, '../..');
// Processing's latest release is the one the deploy pipeline pins for worker deploys (P6-002,
// operations/p6-002/worker.json): the pipeline refuses a worker change unless the live stack
// runs exactly this template, and this test makes main's CDK synth equal it.
const latest: Record<string, string> = {
  Application: 'operations/branding-cleanup/release', HostedRuntime: 'operations/branding-cleanup/release',
  Processing: JSON.parse(readFileSync(join(infra, 'operations/p6-002/worker.json'), 'utf8')).processingRelease,
};

function synth(app: string, context: Record<string, unknown> = {}): Record<string, any> {
  const dir = mkdtempSync(join(tmpdir(), 'marathon-p6-release-'));
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(AWS_|CDK_)/i.test(k)));
  Object.assign(env, { AWS_CONFIG_FILE: join(dir, 'absent-config'), AWS_SHARED_CREDENTIALS_FILE: join(dir, 'absent-credentials'),
    AWS_EC2_METADATA_DISABLED: 'true', CDK_DISABLE_CLI_TELEMETRY: '1', CDK_OUTDIR: dir,
    CDK_CONTEXT_JSON: JSON.stringify({ '@aws-cdk/core:checkSecretUsage': true, ...context }) });
  const p = spawnSync(process.execPath, [resolve(__dirname, `../bin/${app}.js`)], { cwd: infra, env, encoding: 'utf8' });
  assert.equal(p.status, 0, p.stderr);
  return { dir, read: (stack: string) => JSON.parse(readFileSync(join(dir, `MarathonPhotoDev${stack}.template.json`), 'utf8')) };
}
function withoutMetadata(template: any): any {
  const copy = structuredClone(template);
  for (const resource of Object.values(copy.Resources ?? {}) as any[]) delete resource.Metadata;
  return copy;
}
const expected = (stack: string) => JSON.parse(readFileSync(join(infra, latest[stack]!, `${stack}.release.template.json`), 'utf8'));

const hosted = synth('hosted');
const dev = synth('dev');

for (const [stack, assembly, app] of [['Application', hosted, 'hosted'], ['HostedRuntime', hosted, 'hosted'],
  ['Application', dev, 'dev'], ['Processing', dev, 'dev']] as const) {
  test(`P6-001 default ${app} synth of ${stack} equals the latest release template`, () => {
    assert.deepEqual(withoutMetadata(assembly.read(stack)), withoutMetadata(expected(stack)));
  });
}

test('P6-001 live Processing keeps the release activation (no caps, queue link on at 8, cleanup on)', () => {
  const t = dev.read('Processing').Resources;
  assert.equal(t.Worker11F36D0F.Properties.ReservedConcurrentExecutions, undefined);
  assert.equal(t.UploadCleanup938E33F2.Properties.ReservedConcurrentExecutions, undefined);
  const mapping = t.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties;
  assert.equal(mapping.Enabled, true); assert.deepEqual(mapping.ScalingConfig, { MaximumConcurrency: 8 });
  assert.equal(t.UploadCleanupSchedule66CEE25C.Properties.State, 'ENABLED');
});

test('P6-001 sender and sandbox recipient are NoEcho parameters, never literal addresses', () => {
  const app = hosted.read('Application');
  for (const name of ['SenderAddress', 'SandboxRecipientAddress']) assert.equal(app.Parameters[name].NoEcho, true);
  for (const stack of [app, hosted.read('HostedRuntime'), dev.read('Processing')]) {
    assert.doesNotMatch(JSON.stringify(withoutMetadata(stack)).replace(/"AllowedPattern":"(?:[^"\\]|\\.)*"/g, ''), /[\w.+-]+@[\w-]+\.[a-z]{2,}/i);
  }
});

test('P6-001 historical definitions stay available only by explicit request', () => {
  const historical = synth('dev', { p6001LiveRelease: 'false' }).read('Processing').Resources;
  assert.equal(historical.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled, false);
  assert.equal(historical.UploadCleanupSchedule66CEE25C.Properties.State, 'DISABLED');
  const stage2 = synth('hosted', { hostingStage: 'stage2' }).read('HostedRuntime');
  assert.equal(stage2.Parameters.Phase4ActivateApi, undefined);
});

test('P6-001 live configuration refuses any other stage, phase, origin or worker asset', () => {
  assert.throws(() => new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { liveRelease: true }), /stage1 runtime integration/);
  assert.throws(() => new ApplicationStack(new App(), 'MarathonPhotoDevApplication',
    { liveRelease: true, runtimeIntegration: true, frontendStage: 'stage2' }), /stage1 runtime integration/);
  for (const props of [
    { frontendStage: 'stage2' as const, additionalDashboardOrigin: PARTICIPANT_WEB_ORIGIN },
    { frontendStage: 'stage1' as const, gatewayPhase: 'foundation' as const, additionalDashboardOrigin: PARTICIPANT_WEB_ORIGIN },
    { frontendStage: 'stage1' as const },
    { frontendStage: 'stage1' as const, additionalDashboardOrigin: 'https://other.amplify.app' },
  ]) assert.throws(() => new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { ...props, liveRelease: true }), /P6-001 live configuration/);
  assert.throws(() => new ProcessingStack(new App(), 'MarathonPhotoDevProcessing', { liveRelease: true, workerAsset: __dirname }), /WorkerPackageKey/);
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(AWS_|CDK_)/i.test(k)));
  const dir = mkdtempSync(join(tmpdir(), 'marathon-p6-release-bad-'));
  const p = spawnSync(process.execPath, [resolve(__dirname, '../bin/dev.js')], { cwd: infra, encoding: 'utf8',
    env: { ...env, CDK_OUTDIR: dir, AWS_EC2_METADATA_DISABLED: 'true', CDK_CONTEXT_JSON: JSON.stringify({ p6001LiveRelease: 'true' }) } });
  assert.equal(p.status, 1); assert.match(p.stderr, /p6001LiveRelease accepts only false/);
});
