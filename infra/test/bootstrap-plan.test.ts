import assert from 'node:assert/strict';
import { test } from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { bootstrapPlan, securityPolicies } from '../lib/bootstrap-plan';
import { DevStack } from '../lib/dev-stack';

const { foundation, bootstrap } = bootstrapPlan();
const policies = securityPolicies();
const execution = Object.entries(policies).filter(([name]) => name.startsWith('ExecutionPermissions'))
  .flatMap(([, doc]) => doc.Statement);
test('execution role can read only the required CDK bootstrap version parameter', () => {
  const grants = execution.filter((s: any) =>
    s.Action.includes('ssm:GetParameters'));

  assert.deepEqual(grants, [{
    Sid: 'BootstrapVersionRead',
    Effect: 'Allow',
    Action: ['ssm:GetParameters'],
    Resource: {
      'Fn::Sub':
        'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/cdk-bootstrap/hnb659fds/version',
    },
  }]);

  const boundary = policies.ExecutionBoundary!.Statement.find(
    (s: any) => s.Sid === 'RegionalServiceCeiling'
  );

  assert.ok(boundary);
  assert.ok(boundary.Action.includes('ssm:GetParameters'));
});

test('CloudFormation can read default RDS engine parameters during parameter-group creation', () => {
  const grants = execution.filter((s: any) => s.Action.includes('rds:DescribeEngineDefaultParameters'));
  assert.equal(grants.length, 1);
  assert.equal(grants[0].Sid, 'DatabaseRead');
  assert.equal(grants[0].Effect, 'Allow');
  // AWS RDS DescribeEngineDefaultParameters does not support resource-scoped authorization.
  assert.equal(grants[0].Resource, '*');
  assert.deepEqual(grants[0].Condition, { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } });

  const boundary = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Sid === 'RegionalServiceCeiling');
  assert.ok(boundary);
  const elevated = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Sid === 'TemporaryStage3ServiceCeiling');
  assert.ok(elevated);
  assert.ok(elevated.Action.includes('rds:*'));
});

test('temporary P3-002 service elevation excludes IAM/Budgets and explicitly protects existing resources', () => {
  const ceiling = policies.ExecutionBoundary!.Statement;
  const temporary = ceiling.find((s: any) => s.Sid === 'TemporaryStage3ServiceCeiling');
  assert.ok(temporary);
  assert.equal(temporary.Effect, 'Allow');
  assert.equal(temporary.Resource, '*');
  assert.deepEqual(temporary.Condition, { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } });
  assert.deepEqual(temporary.Action, [
    'ec2:*', 'rds:*', 's3:*', 'sqs:*', 'sns:*', 'lambda:*',
    'events:*', 'cloudwatch:*', 'logs:*', 'secretsmanager:*',
  ]);
  assert.ok(temporary.Action.every((action: string) =>
    !action.startsWith('iam:') && !action.startsWith('budgets:') && !action.startsWith('cloudformation:')));

  const protectDB = ceiling.find((s: any) => s.Sid === 'ProtectExistingDatabase1');
  assert.deepEqual(protectDB.Action, ['rds:*']);
  assert.equal(protectDB.Effect, 'Deny');
  assert.deepEqual(protectDB.Resource,
    { 'Fn::Sub': 'arn:${AWS::Partition}:rds:${AWS::Region}:${AWS::AccountId}:db:database-1' });
  const protectAssets = ceiling.find((s: any) => s.Sid === 'ProtectBootstrapAssets');
  assert.equal(protectAssets.Effect, 'Deny');
  assert.match(JSON.stringify(protectAssets.Resource), /cdk-hnb659fds-assets-/);
  assert.ok(protectAssets.Action.includes('s3:DeleteBucket'));
  const protectAlerts = ceiling.find((s: any) => s.Sid === 'ProtectSecurityAlertsTemporary');
  assert.equal(protectAlerts.Effect, 'Deny');
  assert.deepEqual(protectAlerts.Action, ['sns:*', 'events:*']);
  assert.ok(ceiling.filter((s: any) => s.Sid.startsWith('Protect')).every((s: any) => s.Effect === 'Deny'));
});

test('foundation and bootstrap contain no budget resources, grants or execution-boundary actions', () => {
  for (const plan of [foundation, bootstrap, policies]) {
    assert.doesNotMatch(JSON.stringify(plan), /AWS::Budgets::|budgets:|budgets\.amazonaws\.com|MonthlyBudget/);
  }
});

test('bootstrap keeps version contract and restricts operator trust; unused roles are disabled', () => {
  assert.equal(bootstrap.Outputs.BootstrapVersion.Value, '34');
  assert.equal(bootstrap.Resources.CdkBootstrapVersion.Properties.Value, '34');
  assert.notEqual(bootstrap.Parameters.BootstrapVariant.Default, 'AWS CDK: Default Resources');
  assert.equal(bootstrap.Parameters.ApprovedDeploymentPrincipalArn.Default, undefined);
  assert.equal(bootstrap.Rules.SameAccountOperator.Assertions.length, 2);
  for (const name of ['DeploymentActionRole', 'FilePublishingRole']) {
    assert.deepEqual(bootstrap.Resources[name].Properties.AssumeRolePolicyDocument, {
      Version: '2012-10-17', Statement: [{
        Effect: 'Allow', Action: ['sts:AssumeRole', 'sts:TagSession'],
        Principal: { AWS: { 'Fn::Sub': 'arn:${AWS::Partition}:iam::${AWS::AccountId}:root' } },
        Condition: { ArnEquals: { 'aws:PrincipalArn': { Ref: 'ApprovedDeploymentPrincipalArn' } },
          Null: { 'sts:ExternalId': 'true' } },
      }],
    });
  }
  for (const name of ['LookupRole', 'ImagePublishingRole']) {
    assert.equal(bootstrap.Resources[name].Properties.AssumeRolePolicyDocument.Statement[0].Effect, 'Deny');
    assert.match(JSON.stringify(bootstrap.Resources[name].Properties.ManagedPolicyArns), /DisabledBoundary/);
  }
  const trust = bootstrap.Resources.CloudFormationExecutionRole.Properties.AssumeRolePolicyDocument;
  assert.deepEqual(trust, { Version: '2012-10-17', Statement: [{
    Action: 'sts:AssumeRole', Effect: 'Allow', Principal: { Service: 'cloudformation.amazonaws.com' },
  }] });
  assert.doesNotMatch(JSON.stringify(bootstrap), /AdministratorAccess|ReadOnlyAccess|kms:Decrypt|PipelineCrossAccount/);
});

test('every bootstrap role has a pre-existing boundary, without IAM policy creation authority', () => {
  const roles = Object.values(bootstrap.Resources).filter((r: any) => r.Type === 'AWS::IAM::Role') as any[];
  assert.equal(roles.length, 5);
  for (const role of roles) {
    assert.ok(role.Properties.PermissionsBoundary);
    assert.equal(role.Properties.Policies, undefined);
    assert.ok(role.Properties.ManagedPolicyArns.length);
  }
  const cfn = bootstrap.Resources.CloudFormationExecutionRole.Properties;
  assert.equal(cfn.ManagedPolicyArns.length, 3);
  assert.match(JSON.stringify(cfn.PermissionsBoundary), /ExecutionBoundary/);
  for (const p of Object.values(policies)) {
    for (const s of p.Statement.filter((s: any) => s.Effect === 'Allow')) {
      const actions = Array.isArray(s.Action) ? s.Action : [s.Action];
      assert.ok(!actions.some((a: string) => /iam:(AttachRolePolicy|CreatePolicy|CreatePolicyVersion|DeleteRolePermissionsBoundary|CreateUser|CreateAccessKey|CreateServiceLinkedRole)/.test(a)));
      if (s.Sid !== 'TemporaryStage3ServiceCeiling') {
        assert.ok(actions.every((a: string) => !a.includes('*')));
      }
    }
  }
});

test('PassRole is exactly bounded at both delegation hops; IAM writes require runtime boundary', () => {
  const deployment = policies.DeploymentBoundary!.Statement;
  const pass = deployment.filter((s: any) => s.Action.includes('iam:PassRole'));
  assert.equal(pass.length, 1);
  assert.deepEqual(pass, [{ Sid: 'OnlyExecutionRole', Effect: 'Allow', Action: ['iam:PassRole'],
    Resource: { 'Fn::Sub': 'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/cdk-hnb659fds-cfn-exec-role-${AWS::AccountId}-${AWS::Region}' },
    Condition: { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } },
  }]);
  const runtimePass = execution.filter((s: any) => s.Action.includes('iam:PassRole'));
  assert.equal(runtimePass.length, 1);
  assert.deepEqual(runtimePass, [{ Sid: 'PassWorkerToLambda', Effect: 'Allow', Action: ['iam:PassRole'],
    Resource: [{ 'Fn::Sub': 'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/marathon-photo/dev/MarathonPhotoDev-Worker' }],
    Condition: { StringEquals: { 'iam:PassedToService': 'lambda.amazonaws.com' } },
  }]);
  assert.deepEqual(policies.ExecutionBoundary!.Statement.filter((s: any) => s.Action.includes('iam:PassRole')), runtimePass);
  const create = execution.find((s: any) => s.Action.includes('iam:CreateRole'));
  assert.equal(create.Resource.length, 3);
  assert.match(JSON.stringify(create.Condition.ArnEquals['iam:PermissionsBoundary']), /RuntimeBoundary/);
  assert.ok(execution.some((s: any) => s.Effect === 'Deny' && s.Action.includes('iam:DeleteRolePermissionsBoundary')));
  assert.ok(!deployment.some((s: any) => s.Action.includes('cloudformation:DeleteStack')));
  assert.match(JSON.stringify(deployment[0].Resource), /stack\/MarathonPhotoDev\/\*/);
});

test('CloudFormation role lookup and rollback permit only fixed root-path names', () => {
  const permitted = ['Worker', 'DemoApi', 'Upload'];
  const lookup = execution.find((s: any) => s.Sid === 'ExactNamedRoleLookupAndRollback');
  assert.ok(lookup);
  assert.deepEqual(lookup.Action, ['iam:GetRole', 'iam:DeleteRole']);
  assert.deepEqual(lookup.Resource.map((r: any) => r['Fn::Sub']), permitted.map(name =>
    'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-' + name));
  const ceiling = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Sid === 'ExactNamedRoleLookupAndRollback');
  assert.deepEqual(ceiling, lookup, 'permissions boundary must grant identical fallback scope');

  const permits = (action: string, resource: string) => execution.some((s: any) =>
    s.Effect === 'Allow' && s.Action.includes(action) &&
    [s.Resource].flat().some((r: any) => {
      const pattern = (r['Fn::Sub'] as string)
        .replace('${AWS::Partition}', 'aws')
        .replace('${AWS::AccountId}', '089296488629');
      return pattern === resource;
    }));
  for (const name of permitted) {
    const root = 'arn:aws:iam::089296488629:role/MarathonPhotoDev-' + name;
    const nested = 'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-' + name;
    for (const action of ['iam:GetRole', 'iam:DeleteRole']) {
      assert.ok(permits(action, root), 'missing root fallback: ' + action + ' ' + name);
      assert.ok(permits(action, nested), 'missing canonical path: ' + action + ' ' + name);
    }
    for (const action of ['iam:CreateRole', 'iam:PutRolePolicy', 'iam:UpdateAssumeRolePolicy',
      'iam:PutRolePermissionsBoundary', 'iam:DeleteRolePermissionsBoundary']) {
      assert.ok(!permits(action, root), 'root-path fallback must not allow ' + action);
    }
  }
  for (const action of ['iam:GetRole', 'iam:DeleteRole']) {
    assert.ok(!permits(action, 'arn:aws:iam::089296488629:role/database-1'));
    assert.ok(!permits(action, 'arn:aws:iam::089296488629:role/MarathonPhotoDev-Admin'));
  }
});

test('mapping creation uses wildcard resource only with the exact worker ARN and approved region', () => {
  const creation = execution.filter((s: any) => s.Action.includes('lambda:CreateEventSourceMapping'));
  assert.deepEqual(creation, [{
    Sid: 'CreateWorkerMapping', Effect: 'Allow', Action: ['lambda:CreateEventSourceMapping'], Resource: '*',
    Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' }, ArnEquals: {
      'lambda:FunctionArn': { 'Fn::Sub': 'arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:marathon-photo-dev-worker' },
    } },
  }]);
});

test('mapping lifecycle grants only get/update/delete in the same account/region for the exact worker', () => {
  const lifecycle = execution.filter((s: any) => s.Action.some((a: string) =>
    ['lambda:GetEventSourceMapping', 'lambda:UpdateEventSourceMapping', 'lambda:DeleteEventSourceMapping'].includes(a)));
  assert.deepEqual(lifecycle, [{
    Sid: 'WorkerMappingLifecycle', Effect: 'Allow',
    Action: ['lambda:GetEventSourceMapping', 'lambda:UpdateEventSourceMapping', 'lambda:DeleteEventSourceMapping'],
    Resource: { 'Fn::Sub': 'arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:event-source-mapping:*' },
    Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' }, ArnEquals: {
      'lambda:FunctionArn': { 'Fn::Sub': 'arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:function:marathon-photo-dev-worker' },
    } },
  }]);
  // No extra mapping operations or alternate grants can bypass the exact restrictions above.
  const mappingGrants = execution.filter((s: any) => s.Action.some((a: string) => a.includes('EventSourceMapping')));
  assert.equal(mappingGrants.length, 2);
  for (const statement of mappingGrants) {
    const functionArn = statement.Condition.ArnEquals['lambda:FunctionArn']['Fn::Sub'] as string;
    assert.ok(!functionArn.includes('*') && !functionArn.includes('?'));
    assert.ok(functionArn.endsWith(':function:marathon-photo-dev-worker'));
  }
});

test('network relabeling is not allowed and runtime ceiling excludes the database bootstrap secret', () => {
  const tagging = execution.find((s: any) => s.Action.includes('ec2:CreateTags'));
  assert.ok(tagging.Condition.StringEquals['ec2:CreateAction'].length);
  assert.equal(tagging.Condition.StringEquals['aws:RequestTag/env'], 'dev');
  assert.ok(!execution.some((s: any) => s.Action.includes('ec2:DeleteTags')));
  const update = execution.find((s: any) => s.Action.includes('ec2:ModifyVpcAttribute'));
  assert.equal(update.Condition.StringEquals['aws:ResourceTag/project'], 'marathon-photo');
  const secret = policies.RuntimeBoundary!.Statement.find((s: any) => s.Action.includes('secretsmanager:GetSecretValue'));
  assert.equal(secret.Resource.length, 4);
  assert.doesNotMatch(JSON.stringify(secret.Resource), /DatabaseSecret|bootstrap/);
  assert.match(JSON.stringify(secret.Resource), /secret:marathon-photo\/dev\/worker-/);
  assert.ok(policies.RuntimeBoundary!.Statement.some((s: any) => s.Effect === 'Deny' && s.Action.includes('iam:*')));
});

test('bootstrap asset bucket remains private, encrypted, versioned and retains TLS policy', () => {
  assert.equal(bootstrap.Resources.ContainerAssetsRepository, undefined);
  const bucket = bootstrap.Resources.StagingBucket;
  assert.equal(bucket.DeletionPolicy, 'Retain');
  assert.equal(bucket.Properties.VersioningConfiguration.Status, 'Enabled');
  assert.equal(bucket.Properties.BucketEncryption.ServerSideEncryptionConfiguration[0].ServerSideEncryptionByDefault.SSEAlgorithm, 'AES256');
  assert.equal(bucket.Properties.OwnershipControls.Rules[0].ObjectOwnership, 'BucketOwnerEnforced');
  assert.deepEqual(bucket.Properties.PublicAccessBlockConfiguration, {
    BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true,
  });
  const policy = bootstrap.Resources.StagingBucketPolicy;
  assert.equal(policy.DeletionPolicy, 'Retain');
  assert.equal(policy.UpdateReplacePolicy, 'Retain');
  assert.ok(policy.Properties.PolicyDocument.Statement.some((s: any) => s.Condition?.Bool?.['aws:SecureTransport'] === 'false'));
  assert.ok(policy.Properties.PolicyDocument.Statement.some((s: any) => s.Condition?.NumericLessThan?.['s3:TlsVersion'] === 1.2));
});

test('generated foundation policies fit quotas and generated templates contain no dangling references', () => {
  for (const [name, resource] of Object.entries(foundation.Resources) as [string, any][]) {
    assert.equal(resource.DeletionPolicy, 'Retain');
    if (resource.Type !== 'AWS::IAM::ManagedPolicy') continue;
    const resolved = JSON.stringify(resource.Properties.PolicyDocument).replace(/\$\{AWS::Partition\}/g, 'aws')
      .replace(/\$\{AWS::AccountId\}/g, '000000000000').replace(/\$\{AWS::Region\}/g, 'us-east-1');
    assert.ok(resolved.replace(/\s/g, '').length <= 6144, `${name} exceeds managed-policy size limit`);
  }
  const known = new Set([...Object.keys(bootstrap.Resources), ...Object.keys(bootstrap.Parameters),
    'AWS::AccountId', 'AWS::Region', 'AWS::Partition', 'AWS::NoValue']);
  const visit = (value: any): void => {
    if (!value || typeof value !== 'object') return;
    if (value.Ref) assert.ok(known.has(value.Ref), `unknown Ref: ${value.Ref}`);
    if (Array.isArray(value['Fn::GetAtt'])) assert.ok(known.has(value['Fn::GetAtt'][0]));
    if (typeof value['Fn::Sub'] === 'string') {
      for (const match of value['Fn::Sub'].matchAll(/\$\{([^}]+)\}/g)) {
        assert.ok(known.has(match[1]!.split('.')[0]!), `unknown substitution: ${match[1]}`);
      }
    }
    for (const child of Object.values(value)) visit(child);
  };
  visit(bootstrap);
  known.clear();
  for (const name of [...Object.keys(foundation.Resources), ...Object.keys(foundation.Parameters),
    'AWS::AccountId', 'AWS::Region', 'AWS::Partition']) known.add(name);
  visit(foundation);
});

// Resolve each grant to a concrete ARN glob and test it against a concrete target ARN.
const concrete = (value: any): string => (typeof value === 'string' ? value : value['Fn::Sub'])
  .replace(/\$\{AWS::Partition\}/g, 'aws').replace(/\$\{AWS::Region\}/g, 'us-east-1')
  .replace(/\$\{AWS::AccountId\}/g, '000000000000');
const matches = (pattern: string, target: string): boolean => new RegExp(`^${pattern.split('*')
  .map(part => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('.*')}$`).test(target);
const allowed = (action: string, target: string): boolean => execution.some((s: any) => s.Effect === 'Allow'
  && s.Action.includes(action) && [s.Resource].flat().some((r: any) => matches(concrete(r), target)));
const lambdaArn = (name: string) => `arn:aws:lambda:us-east-1:000000000000:function:${name}`;
const ruleArn = (name: string) => `arn:aws:events:us-east-1:000000000000:rule/${name}`;
const topicArn = 'arn:aws:sns:us-east-1:000000000000:MarathonPhotoDev-SecurityAlerts';

test('execution grants cover every named Lambda function and EventBridge rule in the dev stack', () => {
  const stack = Template.fromStack(new DevStack(new App(), 'CoverageDev', { env: { region: 'us-east-1' } })).toJSON();
  const all = Object.values(stack.Resources) as any[];
  const functions = all.filter(r => r.Type === 'AWS::Lambda::Function').map(r => r.Properties.FunctionName);
  const rules = all.filter(r => r.Type === 'AWS::Events::Rule').map(r => r.Properties.Name);
  assert.deepEqual(functions.sort(), ['marathon-photo-dev-upload-cleanup', 'marathon-photo-dev-worker']);
  assert.deepEqual(rules, ['marathon-photo-dev-upload-cleanup']);
  for (const name of functions) {
    for (const action of ['lambda:CreateFunction', 'lambda:UpdateFunctionConfiguration', 'lambda:PutFunctionConcurrency', 'lambda:DeleteFunction']) {
      assert.ok(allowed(action, lambdaArn(name)), `${action} missing for ${name}`);
    }
  }
  for (const action of ['lambda:AddPermission', 'lambda:RemovePermission']) {
    assert.ok(allowed(action, lambdaArn('marathon-photo-dev-upload-cleanup')));
    assert.ok(!allowed(action, lambdaArn('marathon-photo-dev-worker')), 'worker gets no resource-policy edits');
  }
  for (const action of ['events:PutRule', 'events:PutTargets', 'events:RemoveTargets', 'events:DeleteRule', 'events:DescribeRule']) {
    assert.ok(allowed(action, ruleArn('marathon-photo-dev-upload-cleanup')), `${action} missing for cleanup rule`);
  }
  // P3-024 browser uploads: CloudFormation must be able to set the originals bucket CORS rule.
  for (const action of ['s3:PutBucketCORS', 's3:GetBucketCORS']) {
    assert.ok(allowed(action, 'arn:aws:s3:::marathonphotodev-originals1a2b3c4d'), action);
  }
  // Review finding (PR #36): resource-policy and target edits are pinned to the schedule.
  const grant = (action: string) => execution.filter((s: any) => s.Effect === 'Allow' && s.Action.includes(action));
  assert.deepEqual(grant('lambda:AddPermission').map((s: any) => s.Condition), [{ StringEquals: { 'lambda:Principal': 'events.amazonaws.com' } }]);
  const targets = grant('events:PutTargets');
  assert.equal(targets.length, 1);
  assert.equal(concrete(targets[0].Condition['ForAllValues:ArnEquals']['events:TargetArn']), lambdaArn('marathon-photo-dev-upload-cleanup'));
  assert.deepEqual(targets[0].Condition.Null, { 'events:TargetArn': 'false' });
  // During the temporary deployment window, the boundary permits these
  // service actions through explicit service-wide prefixes, not a long action list.
  const ceiling = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Sid === 'TemporaryStage3ServiceCeiling')!.Action;
  assert.ok(['events:*', 'lambda:*', 's3:*'].every(a => ceiling.includes(a)));
  // Denied actions stay outside the ceiling, so the boundary needs no duplicate denies.
  const boundaryActions = policies.ExecutionBoundary!.Statement.flatMap((s: any) => s.Action);
  const permittedBoundaryDenies = new Set(['ProtectExistingDatabase1',
    'ProtectBootstrapAssets', 'ProtectSecurityAlertsTemporary']);
  assert.ok(policies.ExecutionBoundary!.Statement.every((s: any) =>
    s.Effect === 'Allow' || (s.Effect === 'Deny' && permittedBoundaryDenies.has(s.Sid))));
  for (const denied of execution.filter((s: any) => s.Effect === 'Deny' && s.Resource === '*').flatMap((s: any) => s.Action)) {
    assert.ok(!boundaryActions.some((a: string) => matches(denied, a)), denied);
  }
});

test('foundation reports external access to a topic and rule the execution role cannot edit (P3-002 N1)', () => {
  const r = foundation.Resources;
  assert.deepEqual(r.ExternalAccessAnalyzer.Properties, { AnalyzerName: 'MarathonPhotoDev-ExternalAccess', Type: 'ACCOUNT' });
  assert.deepEqual(r.ExternalAccessFindings.Properties.EventPattern,
    { source: ['aws.access-analyzer'], 'detail-type': ['Access Analyzer Finding'], detail: { status: ['ACTIVE'] } });
  assert.equal(r.ExternalAccessFindings.Properties.State, 'ENABLED');
  assert.deepEqual(r.ExternalAccessFindings.Properties.Targets, [{ Id: 'SecurityAlerts', Arn: { Ref: 'SecurityAlerts' } }]);
  assert.deepEqual(r.SecurityAlertSubscription.Properties.Endpoint, { Ref: 'SecurityAlertEmail' });
  assert.equal(foundation.Parameters.SecurityAlertEmail.NoEcho, true);
  assert.equal(foundation.Parameters.SecurityAlertEmail.Default, undefined);
  const [publish, tls] = r.SecurityAlertsPolicy.Properties.PolicyDocument.Statement;
  assert.deepEqual(publish.Principal, { Service: 'events.amazonaws.com' });
  assert.deepEqual(publish.Condition, { ArnEquals: { 'aws:SourceArn': { 'Fn::GetAtt': ['ExternalAccessFindings', 'Arn'] } } });
  assert.equal(tls.Effect, 'Deny');
  for (const action of ['sns:SetTopicAttributes', 'sns:DeleteTopic', 'sns:Unsubscribe']) {
    assert.ok(!allowed(action, topicArn), `${action} must not reach the security topic`);
  }
  assert.ok(!allowed('events:PutRule', ruleArn('marathon-photo-dev-external-access')));
  assert.ok(!execution.some((s: any) => s.Effect === 'Allow' && s.Action.some((a: string) => a.startsWith('access-analyzer:'))));
  const denies = execution.filter((s: any) => s.Effect === 'Deny').map((s: any) => s.Sid);
  assert.ok(denies.includes('NeverEditSecurityMonitoring') && denies.includes('NeverEditSecurityAlerts'));
});

test('every runtime-boundary S3 grant is pinned to this account (P3-002 N2)', () => {
  const s3 = policies.RuntimeBoundary!.Statement.filter((s: any) => s.Effect === 'Allow' && s.Action.some((a: string) => a.startsWith('s3:')));
  assert.equal(s3.length, 4);
  for (const statement of s3) {
    assert.deepEqual(statement.Condition.StringEquals['s3:ResourceAccount'], { 'Fn::Sub': '${AWS::AccountId}' }, statement.Sid);
    assert.equal(statement.Condition.StringEquals['aws:RequestedRegion'], 'us-east-1');
  }
});
