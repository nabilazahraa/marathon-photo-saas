import { App } from 'aws-cdk-lib';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { StorageStack } from '../lib/storage-stack';
import { gen3Origin } from '../lib/runtime-origin';
const app = new App();
const origin = gen3Origin(app.node.tryGetContext('hostedOrigin') ?? '');
new HostedRuntimeStack(app, 'MarathonPhotoDevHostedRuntime', { additionalDashboardOrigin: origin });
new StorageStack(app, 'MarathonPhotoDevStorage', { hostedUploadOrigin: origin });
