import { App } from 'aws-cdk-lib';
import { NetworkStack } from '../lib/network-stack';
import { DatabaseStack } from '../lib/database-stack';
import { StorageStack } from '../lib/storage-stack';
import { MessagingStack } from '../lib/messaging-stack';
import { ApplicationStack } from '../lib/application-stack';
import { ProcessingStack } from '../lib/processing-stack';
import { MonitoringStack } from '../lib/monitoring-stack';

// Seven disabled-runtime definitions; deployment requires the released MS09 manual contract and owner approval.
const app = new App();
const enable = app.node.tryGetContext('enableWorker') as unknown;
if (enable !== undefined && enable !== 'false') throw new Error('MS-05 does not permit worker activation');
const asset = app.node.tryGetContext('workerAsset') as unknown;
if (asset !== undefined && (typeof asset !== 'string' || !asset.trim())) throw new Error('Invalid reviewed worker asset path');
const evidence = app.node.tryGetContext('bootstrapEvidence') as unknown;
if (evidence !== undefined && typeof evidence !== 'string') throw new Error('Invalid bootstrap evidence reference');
const network = new NetworkStack(app);
const database = new DatabaseStack(app); database.addStackDependency(network);
const storage = new StorageStack(app);
const messaging = new MessagingStack(app);
const application = new ApplicationStack(app);
const processing = new ProcessingStack(app, 'MarathonPhotoDevProcessing', {
  ...(typeof asset === 'string' ? { workerAsset: asset } : {}), enableWorker: false,
  ...(typeof evidence === 'string' ? { bootstrapEvidence: evidence } : {}),
});
const monitoring = new MonitoringStack(app);
// Explicit completion dependencies mirror the exact approved eleven-edge import graph.
for (const producer of [database, storage, messaging]) application.addStackDependency(producer);
for (const producer of [network, database, storage, messaging]) processing.addStackDependency(producer);
for (const producer of [database, messaging, processing]) monitoring.addStackDependency(producer);
