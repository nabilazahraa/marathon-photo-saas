import assert from 'node:assert/strict';
import { test } from 'node:test';
import { resolve } from 'node:path';
import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { DevStack } from '../lib/dev-stack';

const template = Template.fromStack(new DevStack(new App(), 'TestDev', { env: { region: 'us-east-1' } }));
const json = template.toJSON();
// CloudFormation is JSON; properties intentionally vary by resource type.
type Resource = { Type: string; Properties?: Record<string, any>; DeletionPolicy?: string; UpdateReplacePolicy?: string };
const resources = json.Resources as Record<string, Resource>;
const ofType = (type: string): Resource[] => Object.values(resources).filter(r => r.Type === type);
const policies = ofType('AWS::IAM::Policy').flatMap(r => r.Properties!.PolicyDocument.Statement);

test('retained buckets and queues retain their own transport policies on deletion and replacement', () => {
  template.resourceCountIs('AWS::S3::BucketPolicy', 2);
  template.resourceCountIs('AWS::SQS::QueuePolicy', 2);
  for (const [id, resource] of Object.entries(resources)) {
    if (!['AWS::S3::Bucket', 'AWS::SQS::Queue'].includes(resource.Type)) continue;
    assert.equal(resource.DeletionPolicy, 'Retain');
    assert.equal(resource.UpdateReplacePolicy, 'Retain');
    const policyType = resource.Type === 'AWS::S3::Bucket' ? 'AWS::S3::BucketPolicy' : 'AWS::SQS::QueuePolicy';
    const attached = ofType(policyType).filter(p => policyType === 'AWS::S3::BucketPolicy'
      ? p.Properties!.Bucket.Ref === id : p.Properties!.Queues.some((q: any) => q.Ref === id));
    assert.equal(attached.length, 1, `exactly one retained transport policy must protect ${id}`);
    const policy = attached[0]!;
    assert.equal(policy.DeletionPolicy, 'Retain');
    assert.equal(policy.UpdateReplacePolicy, 'Retain');
    const statements = policy.Properties!.PolicyDocument.Statement;
    const tlsDeny = statements.find((s: any) => s.Effect === 'Deny' && s.Condition?.Bool?.['aws:SecureTransport'] === 'false');
    assert.ok(tlsDeny);
    assert.equal(tlsDeny.Action, policyType === 'AWS::S3::BucketPolicy' ? 's3:*' : 'sqs:*');
    assert.equal(tlsDeny.Principal.AWS ?? tlsDeny.Principal, '*');
    assert.ok(JSON.stringify(tlsDeny.Resource).includes(id));
    if (policyType === 'AWS::S3::BucketPolicy') {
      assert.ok(statements.some((s: any) => s.Effect === 'Deny' && s.Condition?.NumericLessThan?.['s3:TlsVersion'] === 1.2));
    }
  }
});

test('all application roles use the separately managed runtime boundary and fixed development path', () => {
  template.resourceCountIs('AWS::IAM::Role', 3);
  const names = new Set(['MarathonPhotoDev-Worker', 'MarathonPhotoDev-DemoApi', 'MarathonPhotoDev-Upload']);
  for (const role of ofType('AWS::IAM::Role')) {
    assert.equal(role.Properties!.Path, '/marathon-photo/dev/');
    assert.ok(names.delete(role.Properties!.RoleName));
    assert.match(JSON.stringify(role.Properties!.PermissionsBoundary), /policy\/marathon-photo\/dev\/RuntimeBoundary/);
  }
  assert.equal(names.size, 0);
  template.resourceCountIs('AWS::IAM::ManagedPolicy', 0);
});

test('buckets deny public access, ACLs and insecure transport; no notifications or data expiration', () => {
  template.resourceCountIs('AWS::S3::Bucket', 2);
  for (const bucket of ofType('AWS::S3::Bucket')) {
    assert.deepEqual(bucket.Properties!.PublicAccessBlockConfiguration, {
      BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true,
    });
    assert.equal(bucket.Properties!.BucketEncryption.ServerSideEncryptionConfiguration[0].ServerSideEncryptionByDefault.SSEAlgorithm, 'AES256');
    assert.deepEqual(bucket.Properties!.OwnershipControls.Rules, [{ ObjectOwnership: 'BucketOwnerEnforced' }]);
    assert.deepEqual(bucket.Properties!.LifecycleConfiguration.Rules, [{
      Id: 'AbortAbandonedMultipart', Status: 'Enabled', AbortIncompleteMultipartUpload: { DaysAfterInitiation: 1 },
    }]);
    assert.equal(bucket.Properties!.NotificationConfiguration, undefined);
    assert.equal(bucket.Properties!.VersioningConfiguration, undefined);
    assert.equal(bucket.Properties!.LoggingConfiguration, undefined);
    assert.equal(bucket.DeletionPolicy, 'Retain');
  }
  for (const policy of ofType('AWS::S3::BucketPolicy')) {
    const statements = policy.Properties!.PolicyDocument.Statement;
    assert.ok(statements.some((s: any) => s.Effect === 'Deny' && s.Condition?.Bool?.['aws:SecureTransport'] === 'false'));
    assert.ok(statements.some((s: any) => s.Effect === 'Deny' && s.Condition?.NumericLessThan?.['s3:TlsVersion'] === 1.2));
    assert.ok(!statements.some((s: any) => s.Effect === 'Allow' && JSON.stringify(s.Principal).includes('*')));
  }
});

test('encrypted queue has bounded retry and restricted DLQ redrive', () => {
  template.resourceCountIs('AWS::SQS::Queue', 2);
  template.hasResourceProperties('AWS::SQS::Queue', {
    QueueName: 'marathon-photo-dev-processing', SqsManagedSseEnabled: true,
    VisibilityTimeout: 720, MessageRetentionPeriod: 345600, ReceiveMessageWaitTimeSeconds: 20,
    RedrivePolicy: { deadLetterTargetArn: Match.anyValue(), maxReceiveCount: 20 },
  });
  template.hasResourceProperties('AWS::SQS::Queue', {
    SqsManagedSseEnabled: true, MessageRetentionPeriod: 1209600,
    RedriveAllowPolicy: { redrivePermission: 'byQueue', sourceQueueArns: Match.anyValue() },
  });
  const directSendDeny = ofType('AWS::SQS::QueuePolicy').flatMap(p => p.Properties!.PolicyDocument.Statement)
    .filter((s: any) => s.Sid === 'DenyDirectDeadLetterSend');
  assert.equal(directSendDeny.length, 1);
  assert.equal(directSendDeny[0].Effect, 'Deny');
  assert.equal(directSendDeny[0].Action, 'sqs:SendMessage');
  assert.deepEqual(directSendDeny[0].Principal, { AWS: '*' });
  assert.ok(directSendDeny[0].Condition.ArnNotEquals['aws:SourceArn']);
  for (const item of ofType('AWS::SQS::QueuePolicy')) {
    assert.ok(item.Properties!.PolicyDocument.Statement.some((s: any) => s.Effect === 'Deny' && s.Condition?.Bool?.['aws:SecureTransport'] === 'false'));
  }
});

test('Lambda is a non-consuming infrastructure shell until P3-003/P3-005 are reviewed', () => {
  template.resourceCountIs('AWS::Lambda::Function', 2);
  template.hasResourceProperties('AWS::Lambda::Function', {
    Runtime: 'python3.13', Architectures: ['arm64'], Handler: 'index.handler',
    Timeout: 120, MemorySize: 1024, ReservedConcurrentExecutions: 0,
    Code: { ZipFile: Match.stringLikeRegexp('WORKER_NOT_INSTALLED') },
    VpcConfig: { SecurityGroupIds: Match.anyValue(), SubnetIds: Match.anyValue() },
    Environment: { Variables: Match.objectLike({ MARATHON_BIOMETRICS_ENABLED: 'false' }) },
  });
  template.hasResourceProperties('AWS::Lambda::EventSourceMapping', {
    Enabled: false, BatchSize: 1, FunctionResponseTypes: ['ReportBatchItemFailures'],
    ScalingConfig: { MaximumConcurrency: 2 },
  });
  const env = ofType('AWS::Lambda::Function')[0]!.Properties!.Environment.Variables;
  assert.ok(!Object.keys(env).some(key => /PASSWORD|TOKEN|DSN|ACCESS_KEY/.test(key)));
  assert.ok(!JSON.stringify(env).includes('resolve:secretsmanager:'));
  template.hasResourceProperties('AWS::Logs::LogGroup', { RetentionInDays: 7 });
});

test('activation requires an artifact and bootstrap evidence; other regions are rejected', () => {
  assert.throws(() => new DevStack(new App(), 'Unsafe', { enableWorker: true }), /activation requires/);
  assert.throws(() => new DevStack(new App(), 'Unsafe', { workerAsset: '.', enableWorker: true }), /activation requires/);
  assert.throws(() => new DevStack(new App(), 'WrongRegion', { env: { region: 'eu-west-1' } }), /approved development region/);
});

test('reviewed integration inputs wire an asset, bounded concurrency and partial-batch reporting', () => {
  const integrated = Template.fromStack(new DevStack(new App(), 'Integrated', {
    env: { region: 'us-east-1' }, enableWorker: true,
    workerAsset: resolve(__dirname, '../../test/fixtures/worker'),
    bootstrapEvidence: 'synthetic-test-reference-only',
  }));
  integrated.hasResourceProperties('AWS::Lambda::Function', {
    ReservedConcurrentExecutions: 2,
    Code: { S3Bucket: Match.anyValue(), S3Key: Match.anyValue() },
  });
  integrated.hasResourceProperties('AWS::Lambda::Function', {
    FunctionName: 'marathon-photo-dev-upload-cleanup', ReservedConcurrentExecutions: 0,
    Handler: 'marathon_api.worker.reconcile.cleanup_handler',
  });
  integrated.hasResourceProperties('AWS::Events::Rule', { State: 'DISABLED' });
  integrated.hasResourceProperties('AWS::Lambda::EventSourceMapping', {
    Enabled: true, ScalingConfig: { MaximumConcurrency: 2 },
    FunctionResponseTypes: ['ReportBatchItemFailures'],
  });
});

test('database is PostgreSQL 17, encrypted, isolated, TLS-only and protected against deletion', () => {
  template.hasResourceProperties('AWS::RDS::DBInstance', {
    Engine: 'postgres', EngineVersion: '17.6', DBInstanceClass: 'db.t4g.micro',
    DBName: 'marathon_photo_dev', PubliclyAccessible: false, StorageEncrypted: true,
    StorageType: 'gp3', AllocatedStorage: '20', MaxAllocatedStorage: 30,
    MultiAZ: false, BackupRetentionPeriod: 1, DeletionProtection: true,
    AutoMinorVersionUpgrade: true, AllowMajorVersionUpgrade: false,
    MasterUserPassword: Match.anyValue(),
    EnableCloudwatchLogsExports: Match.absent(),
  });
  const db = ofType('AWS::RDS::DBInstance')[0]!;
  assert.match(JSON.stringify(db.Properties!.MasterUserPassword), /resolve:secretsmanager:/);
  assert.equal(db.DeletionPolicy, 'Snapshot');
  assert.equal(db.UpdateReplacePolicy, 'Snapshot');
  template.hasResourceProperties('AWS::RDS::DBParameterGroup', {
    Family: 'postgres17', Parameters: Match.objectLike({ 'rds.force_ssl': '1', log_statement: 'none', log_min_error_statement: 'panic' }),
  });
  const dbSubnetRefs = ofType('AWS::RDS::DBSubnetGroup')[0]!.Properties!.SubnetIds.map((s: any) => s.Ref);
  assert.equal(dbSubnetRefs.length, 2);
  for (const id of dbSubnetRefs) {
    const assoc = Object.values(resources).find(r => r.Type === 'AWS::EC2::SubnetRouteTableAssociation' && r.Properties!.SubnetId.Ref === id)!;
    const routeTable = assoc.Properties!.RouteTableId.Ref;
    assert.ok(!ofType('AWS::EC2::Route').some(r => r.Properties!.RouteTableId.Ref === routeTable));
    assert.equal(resources[id]!.Properties!.MapPublicIpOnLaunch, false);
  }
});

test('database ingress is only TCP 5432 from worker/demo API security groups', () => {
  const rules = ofType('AWS::EC2::SecurityGroupIngress');
  assert.equal(rules.length, 2);
  for (const rule of rules) {
    assert.equal(rule.Properties!.FromPort, 5432);
    assert.equal(rule.Properties!.ToPort, 5432);
    assert.equal(rule.Properties!.IpProtocol, 'tcp');
    assert.ok(rule.Properties!.SourceSecurityGroupId);
    assert.equal(rule.Properties!.CidrIp, undefined);
  }
  template.resourceCountIs('AWS::EC2::NatGateway', 1);
  template.hasResourceProperties('AWS::EC2::VPCEndpoint', { VpcEndpointType: 'Gateway' });
  assert.match(JSON.stringify(ofType('AWS::EC2::VPCEndpoint')[0]!.Properties!.ServiceName), /s3/);
});

test('separate secrets are generated, retained and readable only by the intended roles', () => {
  template.resourceCountIs('AWS::SecretsManager::Secret', 5);
  const names = new Set(['bootstrap', 'app', 'identity', 'worker', 'public'].map(n => `marathon-photo/dev/${n}`));
  for (const secret of ofType('AWS::SecretsManager::Secret')) {
    assert.ok(names.delete(secret.Properties!.Name));
    assert.ok(secret.Properties!.GenerateSecretString);
    assert.equal(secret.Properties!.SecretString, undefined);
    assert.equal(secret.DeletionPolicy, 'Retain');
  }
  assert.equal(names.size, 0);
  const workerPolicy = Object.entries(resources).find(([id, r]) => id.startsWith('WorkerRoleDefaultPolicy') && r.Type === 'AWS::IAM::Policy')![1];
  const secretGrants = workerPolicy.Properties!.PolicyDocument.Statement.filter((s: any) => s.Action === 'secretsmanager:GetSecretValue');
  assert.equal(secretGrants.length, 1);
  assert.match(JSON.stringify(secretGrants[0].Resource), /workerLogin/);
  assert.doesNotMatch(JSON.stringify(secretGrants), /appLogin|identityLogin|publicLogin|DatabaseSecret/);
});

test('worker logging grants only stream creation and event writes in its pre-created log group', () => {
  const workerPolicy = Object.entries(resources).find(([id, r]) => id.startsWith('WorkerRoleDefaultPolicy') && r.Type === 'AWS::IAM::Policy')![1];
  const grants = workerPolicy.Properties!.PolicyDocument.Statement.filter((s: any) => {
    const list = Array.isArray(s.Action) ? s.Action : [s.Action];
    return list.some((a: string) => a.startsWith('logs:'));
  });
  assert.equal(grants.length, 1);
  assert.equal(grants[0].Effect, 'Allow');
  assert.deepEqual([...grants[0].Action].sort(), ['logs:CreateLogStream', 'logs:PutLogEvents']);
  const logId = Object.entries(resources).find(([, r]) => r.Type === 'AWS::Logs::LogGroup')![0];
  assert.deepEqual(grants[0].Resource, { 'Fn::GetAtt': [logId, 'Arn'] });
});

test('uploader and worker storage grants stay within the approved prefixes', () => {
  const upload = Object.entries(resources).find(([id, r]) => id.startsWith('UploadRoleDefaultPolicy') && r.Type === 'AWS::IAM::Policy')![1];
  assert.equal(upload.Properties!.PolicyDocument.Statement.length, 1);
  assert.deepEqual(upload.Properties!.PolicyDocument.Statement[0].Action, ['s3:PutObject', 's3:AbortMultipartUpload', 's3:ListMultipartUploadParts']);
  assert.match(JSON.stringify(upload.Properties!.PolicyDocument.Statement[0].Resource), /originals\/\*/);
  const workerPolicy = Object.entries(resources).find(([id, r]) => id.startsWith('WorkerRoleDefaultPolicy') && r.Type === 'AWS::IAM::Policy')![1];
  const s3 = workerPolicy.Properties!.PolicyDocument.Statement.filter((s: any) =>
    (Array.isArray(s.Action) ? s.Action : [s.Action]).some((a: string) => a.startsWith('s3:')));
  assert.deepEqual(s3.flatMap((s: any) => s.Action).sort(),
    ['s3:AbortMultipartUpload', 's3:DeleteObject', 's3:GetObject', 's3:ListMultipartUploadParts', 's3:PutObject']);
  const read = s3.find((s: any) => s.Action === 's3:GetObject');
  const write = s3.find((s: any) => s.Action === 's3:PutObject');
  const deletion = s3.find((s: any) => s.Action === 's3:DeleteObject');
  assert.match(JSON.stringify(read.Resource), /originals\/\*/);
  assert.match(JSON.stringify(write.Resource), /previews\/\*/);
  assert.match(JSON.stringify(write.Resource), /thumbnails\/\*/);
  assert.match(JSON.stringify(deletion.Resource), /originals\/\*/);
  assert.deepEqual(deletion.Condition, { Null: { 's3:if-match': 'false' }, StringNotEquals: { 's3:if-match': '*' } });
  const abort = s3.find((s: any) => Array.isArray(s.Action) && s.Action.includes('s3:AbortMultipartUpload'));
  assert.match(JSON.stringify(abort.Resource), /originals\/\*/);
  assert.doesNotMatch(JSON.stringify(abort.Resource), /Previews/);
  assert.doesNotMatch(JSON.stringify(s3), /branding|DeleteObjectVersion|ListBucket/);
  assert.ok(policies.some(s => (s.Action === 'sqs:SendMessage' || s.Action?.includes?.('sqs:SendMessage'))
    && JSON.stringify(s.Resource).includes('Processing')));
});

test('IAM has no managed policies, keys, faces, collections, wildcard actions or secret-wide access', () => {
  template.resourceCountIs('AWS::IAM::AccessKey', 0);
  template.resourceCountIs('AWS::IAM::User', 0);
  for (const role of ofType('AWS::IAM::Role')) assert.equal(role.Properties!.ManagedPolicyArns, undefined);
  for (const statement of policies) {
    const actions: string[] = Array.isArray(statement.Action) ? statement.Action : [statement.Action];
    assert.ok(actions.every(a => !a.includes('*')));
    const recognition = actions.filter(a => a.startsWith('rekognition:'));
    if (recognition.length) {
      assert.deepEqual(recognition, ['rekognition:DetectText']);
      assert.equal(statement.Condition.StringEquals['aws:RequestedRegion'], 'us-east-1');
    }
    if (actions.includes('s3:DeleteObject')) {
      assert.match(JSON.stringify(statement.Resource), /originals\/\*/);
      assert.deepEqual(statement.Condition, { Null: { 's3:if-match': 'false' }, StringNotEquals: { 's3:if-match': '*' } });
    }
    if (statement.Resource === '*') {
      assert.ok(actions.every(a => a.startsWith('ec2:') || a === 'rekognition:DetectText'));
    }
    assert.ok(!actions.some(a => /SendEmail|StartMessageMoveTask|PurgeQueue|DeleteObjectVersion|CreateSecret|PutSecretValue/.test(a)));
  }
  assert.ok(policies.some(s => s.Effect === 'Deny' && s.Condition?.ArnEquals?.['lambda:SourceFunctionArn']));
  assert.ok(policies.some(s => s.Action?.includes?.('sqs:ReceiveMessage')));
});

test('budget is account-wide USD 150 with required privately supplied alert destination', () => {
  template.hasResourceProperties('AWS::Budgets::Budget', {
    Budget: { BudgetName: 'MarathonPhotoDev', BudgetType: 'COST', TimeUnit: 'MONTHLY', BudgetLimit: { Amount: 150, Unit: 'USD' } },
    NotificationsWithSubscribers: [50, 80, 100].map(Threshold => ({
      Notification: { ComparisonOperator: 'GREATER_THAN', NotificationType: 'ACTUAL', Threshold, ThresholdType: 'PERCENTAGE' },
      Subscribers: [{ SubscriptionType: 'SNS', Address: Match.anyValue() }],
    })),
  });
  template.resourceCountIs('AWS::CloudWatch::Alarm', 7);
  for (const alarm of ofType('AWS::CloudWatch::Alarm')) assert.ok(alarm.Properties!.AlarmActions?.length);
  template.resourceCountIs('AWS::CloudWatch::Dashboard', 1);
  template.resourceCountIs('AWS::SNS::Subscription', 1);
  template.hasResourceProperties('AWS::SNS::Subscription', {
    Protocol: 'email', Endpoint: { Ref: 'ApprovedAlertEmail' }, TopicArn: Match.anyValue(),
  });
  const topicId = Object.entries(resources).find(([, r]) => r.Type === 'AWS::SNS::Topic')![0];
  const destination = { Ref: topicId };
  assert.deepEqual(ofType('AWS::SNS::Subscription')[0]!.Properties!.TopicArn, destination);
  for (const entry of ofType('AWS::Budgets::Budget')[0]!.Properties!.NotificationsWithSubscribers) {
    assert.deepEqual(entry.Subscribers, [{ SubscriptionType: 'SNS', Address: destination }]);
  }
  for (const alarm of ofType('AWS::CloudWatch::Alarm')) assert.deepEqual(alarm.Properties!.AlarmActions, [destination]);
  assert.equal(json.Parameters.ApprovedAlertEmail.NoEcho, true);
  assert.equal(json.Parameters.ApprovedAlertEmail.Default, undefined);
  assert.equal(json.Parameters.AlertDestinationApproval.Default, undefined);
  assert.equal(json.Parameters.AlertDestinationApproval.MinLength, 1);
  const pattern = new RegExp(`^${json.Parameters.ApprovedAlertEmail.AllowedPattern}$`);
  assert.ok(pattern.test('synthetic-alerts@example.invalid'));
  for (const invalid of ['', ' ', 'not-an-address', 'a@b', 'x y@example.invalid']) assert.ok(!pattern.test(invalid));
  const snsPolicy = JSON.stringify(ofType('AWS::SNS::TopicPolicy'));
  assert.match(snsPolicy, /budgets.amazonaws.com/);
  assert.match(snsPolicy, /cloudwatch.amazonaws.com/);
  assert.match(snsPolicy, /aws:SourceAccount/);
  assert.match(snsPolicy, /marathon-photo-dev-\*/);
  const budget = ofType('AWS::Budgets::Budget')[0]! as Resource & { DependsOn: string[] };
  const budgetProps = budget.Properties!;
  assert.deepEqual(budgetProps.NotificationsWithSubscribers.map((entry: any) => [
    entry.Notification.Threshold,
    budgetProps.Budget.BudgetLimit.Amount * entry.Notification.Threshold / 100,
  ]), [[50, 75], [80, 120], [100, 150]]);
  assert.ok(budget.DependsOn.some(id => resources[id]!.Type === 'AWS::SNS::TopicPolicy'));
  assert.ok(budget.DependsOn.some(id => resources[id]!.Type === 'AWS::SNS::Subscription'));
  for (const type of ['AWS::Budgets::Budget', 'AWS::SNS::Topic', 'AWS::SNS::TopicPolicy', 'AWS::SNS::Subscription']) {
    assert.equal(ofType(type).length, 1);
    assert.equal(ofType(type)[0]!.DeletionPolicy, 'Retain');
    assert.equal(ofType(type)[0]!.UpdateReplacePolicy, 'Retain');
  }
});

test('taggable infrastructure carries env=dev and deploy account is required, never inferred', () => {
  const untaggable = new Set([
    'AWS::EC2::VPCGatewayAttachment', 'AWS::EC2::SubnetRouteTableAssociation', 'AWS::EC2::Route',
    'AWS::EC2::SecurityGroupIngress', 'AWS::EC2::SecurityGroupEgress', 'AWS::S3::BucketPolicy',
    'AWS::SQS::QueuePolicy', 'AWS::IAM::Policy', 'AWS::SecretsManager::SecretTargetAttachment',
    'AWS::SNS::TopicPolicy', 'AWS::SNS::Subscription', 'AWS::CloudWatch::Dashboard',
    'AWS::Lambda::Permission',
  ]);
  for (const [id, r] of Object.entries(resources)) {
    if (untaggable.has(r.Type)) continue;
    const tags = r.Properties!.Tags ?? r.Properties!.ResourceTags;
    assert.ok(tags?.some((t: any) => t.Key === 'env' && t.Value === 'dev'), `${id} needs env=dev`);
  }
  assert.equal(json.Parameters.ApprovedDevAccount.Default, undefined);
  assert.equal(json.Parameters.ApprovedDevAccount.AllowedPattern, '[0-9]{12}');
  assert.equal(json.Rules.DevelopmentDeploymentOnly.Assertions.length, 2);
  assert.deepEqual(json.Rules.DevelopmentDeploymentOnly.Assertions[1].Assert, {
    'Fn::Equals': [{ Ref: 'AWS::Region' }, 'us-east-1'],
  });
  assert.doesNotMatch(JSON.stringify(json), /AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}/);
});


test('upload recovery schedule and separate function stay disabled with explicit bounded scope', () => {
  template.hasResourceProperties('AWS::Events::Rule', {
    State: 'DISABLED', ScheduleExpression: 'rate(5 minutes)',
    Targets: [Match.objectLike({
      RetryPolicy: { MaximumEventAgeInSeconds: 3600, MaximumRetryAttempts: 2 },
      Input: Match.anyValue(),
    })],
  });
  template.hasResourceProperties('AWS::Lambda::Function', {
    FunctionName: 'marathon-photo-dev-upload-cleanup', ReservedConcurrentExecutions: 0,
    Timeout: 180, Code: { ZipFile: Match.stringLikeRegexp('CLEANUP_NOT_INSTALLED') },
  });
  const rule = ofType('AWS::Events::Rule')[0]!.Properties!;
  assert.match(JSON.stringify(rule.Targets[0].Input), /CleanupOrganizationId/);
  assert.match(JSON.stringify(rule.Targets[0].Input), /CleanupEventId/);
  assert.match(JSON.stringify(rule.Targets[0].Input), /cleanup_limit/);
  assert.ok(!policies.some(s => (Array.isArray(s.Action) ? s.Action : [s.Action]).includes('s3:ListBucket')));
});

test('browser part-upload CORS is opt-in, originals-only, exact-origin PUT with the checksum header (P3-024)', () => {
  const buckets = Object.entries(resources).filter(([, r]) => r.Type === 'AWS::S3::Bucket');
  const withCors = buckets.filter(([, r]) => r.Properties!.CorsConfiguration);
  assert.equal(withCors.length, 1);
  const [id, bucket] = withCors[0]!;
  assert.match(id, /^Originals/);
  const [condition, rules, otherwise] = bucket.Properties!.CorsConfiguration['Fn::If'];
  assert.equal(condition, 'BrowserUploadsEnabled');
  assert.deepEqual(otherwise, { Ref: 'AWS::NoValue' });
  assert.deepEqual(rules, { CorsRules: [{ Id: 'BrowserPartUploads', AllowedMethods: ['PUT'],
    AllowedOrigins: [{ Ref: 'UploadOrigin' }], AllowedHeaders: ['x-amz-checksum-sha256'], ExposedHeaders: ['ETag'], MaxAge: 600 }] });
  assert.deepEqual(json.Conditions.BrowserUploadsEnabled, { 'Fn::Not': [{ 'Fn::Equals': [{ Ref: 'UploadOrigin' }, ''] }] });
  const parameter = json.Parameters.UploadOrigin;
  assert.equal(parameter.Default, '');
  const pattern = new RegExp(parameter.AllowedPattern);
  for (const ok of ['', 'https://dashboard.example.invalid', 'https://a.example.invalid:8443', 'http://localhost:3000']) assert.ok(pattern.test(ok), ok);
  for (const bad of ['*', 'https://*.example.invalid', 'http://dashboard.example.invalid', 'https://example.invalid/path',
    'https://example.invalid,https://evil.invalid', 'null', 'https://localhost.evil.invalid@x', 'http://localhost.evil.invalid']) assert.ok(!pattern.test(bad), bad);
});
