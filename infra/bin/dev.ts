import { App } from 'aws-cdk-lib';
import { NetworkStack } from '../lib/network-stack';
import { DatabaseStack } from '../lib/database-stack';
import { StorageStack } from '../lib/storage-stack';
import { MessagingStack } from '../lib/messaging-stack';
import { TransitionalConsumerStack } from '../lib/transitional-consumer-stack';

// Local MS-04 transition only: all five templates refuse deployment through a CFN rule.
// MS-05 will replace the temporary23-resource owner; it is not implemented here.
const app = new App();
const enable = app.node.tryGetContext('enableWorker') as unknown;
if (enable !== undefined && enable !== 'false') throw new Error('MS-04 does not permit worker activation');
const asset = app.node.tryGetContext('workerAsset') as unknown;
if (asset !== undefined && (typeof asset !== 'string' || !asset.trim())) throw new Error('Invalid reviewed worker asset path');
const evidence = app.node.tryGetContext('bootstrapEvidence') as unknown;
if (evidence !== undefined && typeof evidence !== 'string') throw new Error('Invalid bootstrap evidence reference');
const network = new NetworkStack(app);
const database = new DatabaseStack(app); database.addStackDependency(network);
const storage = new StorageStack(app);
const messaging = new MessagingStack(app);
const consumers = new TransitionalConsumerStack(app, 'MarathonPhotoDev', {
  ...(typeof asset === 'string' ? { workerAsset: asset } : {}), enableWorker: false,
  ...(typeof evidence === 'string' ? { bootstrapEvidence: evidence } : {}),
});
// Explicit Network completion is required; imports of subnet IDs alone are insufficient.
for (const producer of [network, database, storage, messaging]) consumers.addStackDependency(producer);
