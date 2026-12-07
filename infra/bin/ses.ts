import { App } from 'aws-cdk-lib';
import { SesStack } from '../lib/ses-stack';

// Separate entry point: never instantiate HostedRuntime, Application or security stacks.
new SesStack(new App());
