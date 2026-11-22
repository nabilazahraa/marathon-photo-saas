import { App } from 'aws-cdk-lib';
import { DevStack } from '../lib/dev-stack';

// No lookups, SDK calls or dependence on the current AWS credential chain.
const app = new App();
const workerAsset = app.node.tryGetContext('workerAsset') as unknown;
const enableWorker = app.node.tryGetContext('enableWorker') as unknown;
const bootstrapEvidence = app.node.tryGetContext('bootstrapEvidence') as unknown;
if (enableWorker !== undefined && enableWorker !== 'true' && enableWorker !== 'false') {
  throw new Error('enableWorker must be true or false');
}
if (workerAsset !== undefined && (typeof workerAsset !== 'string' || !workerAsset.trim())) {
  throw new Error('workerAsset must name the reviewed P3-005 Lambda asset directory');
}
if (bootstrapEvidence !== undefined && typeof bootstrapEvidence !== 'string') {
  throw new Error('bootstrapEvidence must reference the reviewed database bootstrap record');
}
new DevStack(app, 'MarathonPhotoDev', {
  // Account intentionally unresolved at synth. CloudFormation rules restrict deployment.
  env: { region: 'us-east-1' },
  ...(typeof workerAsset === 'string' ? { workerAsset } : {}),
  enableWorker: enableWorker === 'true',
  ...(typeof bootstrapEvidence === 'string' ? { bootstrapEvidence } : {}),
});
