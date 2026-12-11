import { App } from 'aws-cdk-lib';
import { DeployPipelineStack } from '../lib/deploy-pipeline-stack';

// Separate entry point (P6-002): only the GitHub deploy role; never the runtime stacks.
new DeployPipelineStack(new App());
