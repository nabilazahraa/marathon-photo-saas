import { Aws, CfnOutput, CfnParameter, CfnRule, Fn, RemovalPolicy, Stack, aws_iam as iam } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { RestrictedDevelopmentSynthesizer } from './stack-contracts';

export function hostedBoundaryStatements(stack: Stack, options: { webSessions?: boolean } = {}): Record<string, iam.PolicyStatement[]> {
  const repository = stack.formatArn({ service: 'ecr', resource: 'repository', resourceName: 'marathon-photo-dev-api' });
  const secret = (name: string) => Fn.sub('arn:${AWS::Partition}:secretsmanager:us-east-1:${AWS::AccountId}:secret:marathon-photo/dev/' + name + '-*');
  const denyAdministration = () => new iam.PolicyStatement({
    effect: iam.Effect.DENY, actions: ['iam:*', 'organizations:*', 'account:*'], resources: ['*'],
  });
  const policies = {
    WebSessionBoundary: [
      new iam.PolicyStatement({ actions: ['dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:DeleteItem'], resources: [
        Fn.sub('arn:${AWS::Partition}:dynamodb:us-east-1:${AWS::AccountId}:table/marathon-photo-dev-web-auth')],
        conditions: { 'ForAllValues:StringLike': { 'dynamodb:LeadingKeys': ['session#*', 'pending#*'] },
          Null: { 'dynamodb:LeadingKeys': 'false' } } }),
      new iam.PolicyStatement({ actions: ['kms:GenerateDataKey', 'kms:Decrypt'], resources: [
        Fn.sub('arn:${AWS::Partition}:kms:us-east-1:${AWS::AccountId}:key/*')],
        conditions: { StringEquals: { 'aws:ResourceTag/project': 'marathon-photo', 'aws:ResourceTag/env': 'dev',
          'aws:ResourceTag/component': 'web-session', 'kms:EncryptionContext:scope': 'marathon-photo-dev-web-auth' } } }),
      denyAdministration(),
    ],
    TaskExecutionBoundary: [
      new iam.PolicyStatement({ actions: ['ecr:GetAuthorizationToken'], resources: ['*'],
        conditions: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } } }),
      new iam.PolicyStatement({ actions: ['ecr:BatchCheckLayerAvailability', 'ecr:GetDownloadUrlForLayer', 'ecr:BatchGetImage'], resources: [repository] }),
      new iam.PolicyStatement({ actions: ['logs:CreateLogStream', 'logs:PutLogEvents'], resources: [
        Fn.sub('arn:${AWS::Partition}:logs:us-east-1:${AWS::AccountId}:log-group:MarathonPhotoDev-HostedRuntime-v1:log-stream:*'),
      ] }),
      denyAdministration(),
    ],
    InitializerBoundary: [
      new iam.PolicyStatement({ actions: ['secretsmanager:GetSecretValue'],
        resources: ['bootstrap', 'app', 'identity', 'public', 'worker'].map(secret) }),
      new iam.PolicyStatement({ actions: ['rds:DescribeDBInstances'], resources: [
        Fn.sub('arn:${AWS::Partition}:rds:us-east-1:${AWS::AccountId}:db:marathonphotodev-database-v1'),
      ] }),
      denyAdministration(),
    ],
  };
  if (options.webSessions === false) {
    const { WebSessionBoundary, ...stage1 } = policies;
    return stage1;
  }
  return policies;
}

/** Separate security-operator proposal; it never expands the existing CFN ceiling. */
export class HostedSecurityAmendment extends Stack {
  constructor(scope: Construct, options: { webSessions?: boolean } = {}) {
    super(scope, 'MarathonPhotoDevHostedSecurity', { env: { region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    new CfnRule(this, 'LocalAmendmentOnly', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved development account' },
      { assert: Fn.conditionEquals(Aws.REGION, 'us-east-1'), assertDescription: 'Restricted development region' },
      ...(options.webSessions !== false ? [{ assert: Fn.conditionEquals('LOCAL_ONLY', 'RELEASED'),
        assertDescription: 'Stage2 security requires a separate reviewed release' }] : []),
    ] });
    for (const [name, statements] of Object.entries(hostedBoundaryStatements(this, options))) {
      const policy = new iam.ManagedPolicy(this, name, {
        managedPolicyName: name, path: '/marathon-photo/dev/', statements,
      });
      policy.applyRemovalPolicy(RemovalPolicy.RETAIN);
      new CfnOutput(this, name + 'Arn', { value: policy.managedPolicyArn });
    }
  }
}
