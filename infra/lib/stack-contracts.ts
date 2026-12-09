import {
  CfnOutput, CfnParameter, CfnRule, DefaultStackSynthesizer, Fn, Stack, StackProps, Tags,
  ISynthesisSession, SynthesizeStackArtifactOptions,
} from 'aws-cdk-lib';
import { Construct } from 'constructs';

export const producerKeys = {
  Network: ['VpcId', 'WorkerSubnet1Id', 'WorkerSubnet1Az', 'DatabaseSubnet1Id', 'DatabaseSubnet1Az',
    'WorkerSubnet2Id', 'WorkerSubnet2Az', 'DatabaseSubnet2Id', 'DatabaseSubnet2Az',
    'WorkerSecurityGroupId', 'DatabaseSecurityGroupId', 'DemoApiSecurityGroupId'],
  Database: ['Identifier', 'EndpointAddress', 'EndpointPort', 'DatabaseName', 'WorkerSecretArn',
    'AppSecretArn', 'IdentitySecretArn', 'PublicSecretArn'],
  Storage: ['OriginalsBucketName', 'OriginalsBucketArn', 'PreviewsBucketName', 'PreviewsBucketArn'],
  Messaging: ['ProcessingQueueUrl', 'ProcessingQueueArn', 'ProcessingQueueName',
    'DeadLetterQueueUrl', 'DeadLetterQueueArn', 'DeadLetterQueueName'],
} as const;
export const processingKeys = ['WorkerFunctionName', 'CleanupFunctionName'] as const;
export type Producer = keyof typeof producerKeys | 'Processing';
const keysFor = (producer: Producer): readonly string[] => producer === 'Processing' ? processingKeys : producerKeys[producer];
export function exportName(producer: Producer, key: string): string {
  if (!keysFor(producer).includes(key)) throw new Error('Unknown v1 export contract');
  return `MarathonPhotoDev:${producer}:v1:${key}`;
}
export const importValue = (producer: Producer, key: string): string => Fn.importValue(exportName(producer, key));
export function publishValues(stack: Stack, producer: Producer, values: Record<string, string>): void {
  if (Object.keys(values).length !== keysFor(producer).length) throw new Error('Incomplete producer exports');
  for (const key of keysFor(producer)) {
    const value = values[key];
    if (value === undefined) throw new Error('Missing producer export');
    new CfnOutput(stack, key, { value, exportName: exportName(producer, key) });
  }
}
// C1 is a fixed default-bus rule identity, never caller-controlled or a reverse import.
export const cleanupRuleArn = (): string => Fn.sub(
  'arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup',
);
/** P4-008: per-event face collections are named marathon-<org>-<event> (P4-003 collection_id). */
export const faceCollectionsArn = (): string => Fn.sub(
  'arn:${AWS::Partition}:rekognition:us-east-1:${AWS::AccountId}:collection/marathon-*',
);

export class RestrictedDevelopmentSynthesizer extends DefaultStackSynthesizer {
  constructor() { super({ qualifier: 'hnb659fds', useLookupRoleForStackOperations: false }); }
  protected override addBootstrapVersionRule(required: number, parameter: string): void {
    super.addBootstrapVersionRule(Math.max(34, required), parameter);
  }
  protected override emitArtifact(session: ISynthesisSession, options: SynthesizeStackArtifactOptions = {}): void {
    super.emitArtifact(session, { ...options, requiresBootstrapStackVersion: Math.max(34, options.requiresBootstrapStackVersion ?? 0) });
  }
}

/** MS09 release: only the legacy transitional template retains the local-only prohibition. */
export class DevelopmentStack extends Stack {
  constructor(scope: Construct, id: string, props: StackProps = {}) {
    if (!['MarathonPhotoDevNetwork', 'MarathonPhotoDevDatabase', 'MarathonPhotoDevStorage',
      'MarathonPhotoDevMessaging', 'MarathonPhotoDev', 'MarathonPhotoDevApplication',
      'MarathonPhotoDevProcessing', 'MarathonPhotoDevMonitoring'].includes(id)) throw new Error('Unapproved transitional stack name');
    if ((props.env?.region && props.env.region !== 'us-east-1') || (props.stackName && props.stackName !== id)
      || props.synthesizer) throw new Error('Stack identity, region and restricted synthesizer are fixed');
    super(scope, id, { ...props, stackName: id, env: { ...props.env, region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    for (const [key, value] of Object.entries({ env: 'dev', project: 'marathon-photo', task: 'P3-002' })) Tags.of(this).add(key, value);
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}',
      description: 'Owner-verified existing non-production account; supply only after production_aws approval.' });
    new CfnRule(this, 'DevelopmentDeploymentOnly', { assertions: [
      { assert: Fn.conditionEquals(Fn.ref('AWS::AccountId'), account.valueAsString), assertDescription: 'Target must match the owner-approved development account.' },
      { assert: Fn.conditionEquals(Fn.ref('AWS::Region'), 'us-east-1'), assertDescription: 'Development resources are restricted to us-east-1.' },
    ] });
    if (id === 'MarathonPhotoDev') new CfnRule(this, 'MS04TransitionalDeploymentProhibited', { assertions: [
      { assert: Fn.conditionEquals('MS04_LOCAL_ONLY', 'DEPLOYMENT_PROHIBITED'),
        assertDescription: 'MS-04 is a local transition. No deployment is permitted; MS-05 and later gates remain outstanding.' },
    ] });
  }
}
