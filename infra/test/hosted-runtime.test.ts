import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { ApplicationStack } from '../lib/application-stack';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { hostedBoundaryStatements, HostedSecurityAmendment } from '../lib/hosted-security';
import { runtimeOriginInputs } from '../lib/runtime-origin';
import { securityPolicies } from '../lib/bootstrap-plan';
import { hostedDeliveryPolicies } from '../lib/hosted-delivery';
import { HostedWebSessionsStack } from '../lib/hosted-web-sessions';
import { hostedProvisioningPolicies } from '../lib/hosted-provisioning';

test('API and upload roles prohibit original reads, permit scoped metadata and derivative signing', () => {
  const template = Template.fromStack(new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { runtimeIntegration: true })).toJSON();
  const policies = Object.values(template.Resources).filter((r: any) => r.Type === 'AWS::IAM::Policy') as any[];
  const statements = policies.flatMap((p: any) => p.Properties.PolicyDocument.Statement);
  const actions = (s: any): string[] => Array.isArray(s.Action) ? s.Action : [s.Action];
  const denies = statements.filter(s => s.Effect === 'Deny' && actions(s).includes('s3:GetObject'));
  assert.equal(denies.length, 2);
  const listing = statements.find(s => actions(s).includes('s3:ListBucket'));
  assert.deepEqual(listing.Condition, {
    StringLike: { 's3:prefix': 'originals/*' }, NumericLessThanEquals: { 's3:max-keys': '1' },
  });
  const reads = statements.filter(s => s.Effect === 'Allow' && actions(s).includes('s3:GetObject') && s.Sid !== 'BrandingObjects');
  assert.equal(reads.length, 1);
  assert.match(JSON.stringify(reads[0]), /previews|thumbnails/);
  assert.doesNotMatch(JSON.stringify(reads[0]), /originals\//);
  // P4-007: logo and cover objects only, never originals/* (the read deny above stays).
  // Branding cleanup: the API also deletes replaced and removed logo and cover files.
  const branding = statements.filter(s => s.Sid === 'BrandingObjects');
  assert.equal(branding.length, 1);
  assert.equal(branding[0].Effect, 'Allow');
  assert.deepEqual(actions(branding[0]).sort(), ['s3:DeleteObject', 's3:GetObject', 's3:PutObject']);
  assert.match(JSON.stringify(branding[0].Resource), /OriginalsBucketArn.*\/branding\/\*/);
  assert.doesNotMatch(JSON.stringify(branding[0].Resource), /originals\//);
  const ceiling = securityPolicies({ hostedRuntime: true }).RuntimeBoundary!;
  assert.ok(ceiling.Statement.some((s: any) => s.Sid === 'OriginalMetadata'));
  assert.ok(ceiling.Statement.some((s: any) => s.Sid === 'VariantReads'));
  const ceilingBranding = ceiling.Statement.filter((s: any) => s.Sid === 'BrandingObjects');
  assert.equal(ceilingBranding.length, 1);
  // The boundary's wildcard ceiling stays on branding/* only (it is near its size limit).
  assert.deepEqual(ceilingBranding[0].Action, ['s3:*Object']);
  assert.match(JSON.stringify(ceilingBranding[0].Resource), /marathonphotodev-originals\*\/branding\/\*/);
  assert.ok(!securityPolicies({ hostedRuntime: false }).RuntimeBoundary!.Statement.some((s: any) => s.Sid === 'BrandingObjects'));
});

test('hosted tasks share existing RDS, remain private and default to no running API tasks', () => {
  const template = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  const resources = Object.values(template.Resources) as any[];
  assert.equal(resources.filter(r => r.Type === 'AWS::RDS::DBInstance').length, 0);
  assert.equal(resources.filter(r => r.Type === 'AWS::S3::Bucket').length, 0);
  assert.equal(resources.filter(r => r.Type === 'AWS::SQS::Queue').length, 0);
  assert.equal(resources.filter(r => r.Type === 'AWS::EC2::Instance').length, 0);
  const service = resources.find(r => r.Type === 'AWS::ECS::Service').Properties;
  assert.equal(service.NetworkConfiguration.AwsvpcConfiguration.AssignPublicIp, 'DISABLED');
  assert.equal(service.EnableExecuteCommand, false);
  assert.equal(template.Parameters.ApiDesiredCount.Default, 0);
  const issuer = new RegExp(template.Parameters.CognitoIssuer.AllowedPattern);
  assert.ok(issuer.test('https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic'));
  assert.equal(issuer.test('https://cognito-idp.us-east-1XamazonawsXcom/us-east-1_Synthetic'), false);
  const tasks = resources.filter(r => r.Type === 'AWS::ECS::TaskDefinition').map(r => r.Properties);
  assert.equal(tasks.length, 2);
  for (const task of tasks) {
    assert.equal(task.RuntimePlatform.CpuArchitecture, 'ARM64');
    assert.deepEqual(task.RequiresCompatibilities, ['FARGATE']);
    assert.equal(task.ContainerDefinitions[0].ReadonlyRootFilesystem, true);
    assert.match(JSON.stringify(task.ContainerDefinitions[0].Image), /ApiImageDigest/);
    assert.match(JSON.stringify(task.ContainerDefinitions[0].Environment), /EndpointAddress/);
    assert.doesNotMatch(JSON.stringify(task), /MARATHON_MIGRATION_DSN|MARATHON_APP_DSN|localhost/);
  }
  const api = tasks.find(t => t.Family === 'marathon-photo-dev-api');
  const init = tasks.find(t => t.Family === 'marathon-photo-dev-initialize');
  assert.doesNotMatch(JSON.stringify(api), /BOOTSTRAP_SECRET|WORKER_SECRET/);
  assert.match(JSON.stringify(init), /BOOTSTRAP_SECRET/);
  assert.deepEqual(init.ContainerDefinitions[0].Command.slice(0, 4), ['-m', 'marathon_api.initialize_hosted', '--mode', 'verify']);
  assert.doesNotMatch(JSON.stringify(template.Rules), /LOCAL_ONLY/);
  assert.equal(resources.filter(r => r.Type === 'AWS::Lambda::Function').length, 0);
});

test('initializer and execution ceilings do not grant runtime database administration', () => {
  const app = new App();
  const stack = new HostedSecurityAmendment(app);
  const documents = hostedBoundaryStatements(stack);
  const execution = stack.resolve(documents.TaskExecutionBoundary!.map(s => s.toStatementJson()));
  const init = stack.resolve(documents.InitializerBoundary!.map(s => s.toStatementJson()));
  assert.doesNotMatch(JSON.stringify(execution), /secretsmanager|s3:|rds:/);
  assert.match(JSON.stringify(init), /bootstrap/);
  assert.doesNotMatch(JSON.stringify(init.filter((s: any) => s.Effect === 'Allow')), /iam:|s3:|sqs:|rekognition:/);
  const security = Template.fromStack(stack).toJSON();
  assert.equal(Object.values(security.Resources).filter((r: any) => r.Type === 'AWS::IAM::ManagedPolicy').length, 3);
  assert.match(JSON.stringify(security.Rules), /LOCAL_ONLY/);
});

test('shared web sessions retain encrypted ephemeral state and restrict the selected Amplify compute role', () => {
  const template = Template.fromStack(new HostedWebSessionsStack(new App())).toJSON();
  const resources = Object.values(template.Resources) as any[];
  const table = resources.find(r => r.Type === 'AWS::DynamoDB::Table');
  assert.equal(table.Properties.TableName, 'marathon-photo-dev-web-auth');
  assert.deepEqual(table.Properties.TimeToLiveSpecification, { AttributeName: 'ttl', Enabled: true });
  assert.equal(table.Properties.SSESpecification.SSEEnabled, true);
  assert.equal(table.DeletionPolicy, 'Retain');
  const role = resources.find(r => r.Type === 'AWS::IAM::Role').Properties;
  assert.match(JSON.stringify(role.PermissionsBoundary), /WebSessionBoundary/);
  const trust = role.AssumeRolePolicyDocument.Statement[0];
  assert.equal(trust.Principal.Service, 'amplify.amazonaws.com');
  assert.ok(trust.Condition.StringEquals['aws:SourceAccount']);
  assert.match(JSON.stringify(trust.Condition.ArnEquals['aws:SourceArn']), /AmplifyAppId/);
  const actions = role.Policies.flatMap((p: any) => p.PolicyDocument.Statement.flatMap((s: any) => s.Action));
  assert.deepEqual(actions.sort(), ['dynamodb:DeleteItem', 'dynamodb:GetItem', 'dynamodb:PutItem', 'kms:Decrypt', 'kms:GenerateDataKey'].sort());
  assert.doesNotMatch(JSON.stringify(role), /s3:|rds:|secretsmanager:|dynamodb:Scan|dynamodb:Query/);
  assert.match(JSON.stringify(template.Rules), /LOCAL_ONLY/);
});

test('hosting provisioning policies fit IAM quotas and separate bounded deployment from data access', () => {
  const scope = { account: '000000000000', vpcId: 'vpc-00000000',
    privateSubnets: ['subnet-00000000', 'subnet-11111111'] as [string, string],
    amplifyAppId: 'dsynthetic', workerAssetKey: 'a'.repeat(64) + '.zip' };
  const policies = hostedProvisioningPolicies(scope);
  for (const shard of policies.HostingExecutionPolicies) assert.ok(JSON.stringify(shard).length <= 6144);
  assert.ok(JSON.stringify(policies.HostingExecutionBoundary).length <= 6144);
  const statements = policies.HostingExecutionPolicies.flatMap(p => p.Statement);
  const api = statements.find(s => s.Sid === 'PrivateServiceCreate')!;
  assert.deepEqual((api.Condition as any).Bool, { 'ecs:auto-assign-public-ip': 'false', 'ecs:enable-execute-command': 'false' });
  for (const name of ['TaskExecution', 'Initializer', 'WebSession']) {
    const create = statements.find(s => s.Sid === 'Create' + name)!;
    assert.match((create.Condition as any).StringEquals['iam:PermissionsBoundary'], new RegExp(name + 'Boundary$'));
  }
  assert.doesNotMatch(JSON.stringify(statements), /AdministratorAccess|secretsmanager:GetSecretValue|lambda:|rds:|dynamodb:GetItem/);
  assert.equal(policies.WorkerAssetPublisher.Statement[0]!.Resource,
    'arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1/' + scope.workerAssetKey);
  assert.match(JSON.stringify(policies.AmplifyComputeBinding), /apps\/dsynthetic/);
  assert.throws(() => hostedProvisioningPolicies({ ...scope, privateSubnets: ['subnet-00000000', 'subnet-00000000'] }));
  assert.throws(() => hostedProvisioningPolicies({ ...scope, workerAssetKey: '*' }));
});

test('origin renderer preserves one exact origin and rejects ambiguous browser origins', () => {
  const inputs = runtimeOriginInputs('https://dashboard.example.invalid');
  assert.equal(inputs.StorageParameters[0]!.ParameterValue, inputs.HostedParameters[0]!.ParameterValue);
  assert.deepEqual(inputs.CorsConfiguration.CORSRules[0]!.AllowedHeaders, ['x-amz-checksum-sha256']);
  assert.deepEqual(inputs.CorsConfiguration.CORSRules[0]!.ExposeHeaders, ['ETag']);
  for (const origin of [
    'http://dashboard.example.invalid', 'https://dashboard.example.invalid/', 'https://u:p@dashboard.example.invalid',
    'https://*.example.invalid', 'https://dashboard.example.invalid/path', 'https://dashboard.example.invalid?x=1',
  ]) assert.throws(() => runtimeOriginInputs(origin));
});

test('delivery grants pin initializer revision, cluster and ECS PassRole without runtime AWS administration', () => {
  const task = 'arn:aws:ecs:us-east-1:000000000000:task-definition/marathon-photo-dev-initialize:7';
  const policies = hostedDeliveryPolicies('000000000000', task);
  const run = policies.InitializationOperator.Statement[0]!;
  assert.equal(run.Resource, task);
  assert.deepEqual(run.Action, ['ecs:RunTask']);
  const pass = policies.InitializationOperator.Statement[2]!;
  assert.equal(pass.Condition!.StringEquals!['iam:PassedToService'], 'ecs-tasks.amazonaws.com');
  assert.doesNotMatch(JSON.stringify(policies), /AdministratorAccess|secretsmanager:|s3:|rds:|ecs:UpdateService/);
  for (const invalid of [task.replace(':7', ':*'), task.replace(':7', ':latest'),
    task.replace('initialize', 'api'), task.replace('us-east-1', 'us-west-2'),
    task.replace('000000000000', '111111111111')]) {
    assert.throws(() => hostedDeliveryPolicies('000000000000', invalid));
  }
});
