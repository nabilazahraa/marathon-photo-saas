import { App } from 'aws-cdk-lib';
import { HostedWebSessionsStack } from '../lib/hosted-web-sessions';

// Isolated frontend candidate. Never synthesize/redeploy API or processing here.
new HostedWebSessionsStack(new App(), { gen3: true });
