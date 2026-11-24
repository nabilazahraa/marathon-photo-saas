import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { bootstrapPlan, securityPolicies } from '../lib/bootstrap-plan';
import { DevStack } from '../lib/dev-stack';

const withoutStatementIds = (statements: any[]) => statements.map(({ Sid: _sid, ...statement }: any) => statement);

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
    (s: any) => s.Action.includes('lambda:CreateFunction')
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
    s.Action.includes('lambda:CreateFunction'));
  assert.ok(boundary);
  assert.ok(boundary.Action.includes('rds:DescribeEngineDefaultParameters'));
  assert.deepEqual(boundary.Condition, { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } });
});

test('execution boundary permits only enumerated regional service actions and scoped IAM grants', () => {
  const statements = policies.ExecutionBoundary!.Statement;
  const [regional, ...identity] = statements;
  assert.equal(regional.Sid, undefined);
  assert.equal(regional.Effect, 'Allow');
  assert.equal(regional.Resource, '*');
  assert.deepEqual(regional.Condition, { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } });

  const allowed = execution.filter((s: any) => s.Effect === 'Allow');
  const serviceActions = new Set(allowed.flatMap((s: any) => s.Action)
    .filter((action: string) => !action.startsWith('iam:')));
  assert.deepEqual([...regional.Action].sort(), [...serviceActions].sort());
  assert.ok(regional.Action.every((action: string) => !action.includes('*')
    && !action.startsWith('iam:') && !action.startsWith('budgets:') && !action.startsWith('cloudformation:')));
  assert.deepEqual(identity, withoutStatementIds(allowed.filter((s: any) =>
    s.Action.every((action: string) => action.startsWith('iam:')))));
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
      assert.ok(actions.every((a: string) => !a.includes('*')));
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
  assert.deepEqual(policies.ExecutionBoundary!.Statement.filter((s: any) => s.Action.includes('iam:PassRole')), withoutStatementIds(runtimePass));
  const create = execution.find((s: any) => s.Action.includes('iam:CreateRole'));
  assert.equal(create.Resource.length, 3);
  assert.match(JSON.stringify(create.Condition.ArnEquals['iam:PermissionsBoundary']), /RuntimeBoundary/);
  assert.ok(execution.some((s: any) => s.Effect === 'Deny' && s.Action.includes('iam:DeleteRolePermissionsBoundary')));
  assert.ok(!deployment.some((s: any) => s.Action.includes('cloudformation:DeleteStack')));
  assert.match(JSON.stringify(deployment[0].Resource), /stack\/MarathonPhotoDev\/\*/);
});

test('CloudFormation role lookup and rollback permit only fixed root-path names', () => {
  const permitted = ['Worker', 'DemoApi', 'Upload'];
  const lookup = execution.find((s: any) => s.Action.length === 2 && s.Action.includes('iam:GetRole') && s.Action.includes('iam:DeleteRole'));
  assert.ok(lookup);
  assert.deepEqual(lookup.Action, ['iam:GetRole', 'iam:DeleteRole']);
  assert.deepEqual(lookup.Resource.map((r: any) => r['Fn::Sub']), permitted.map(name =>
    'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-' + name));
  const ceiling = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Action.length === 2 && s.Action.includes('iam:GetRole') && s.Action.includes('iam:DeleteRole'));
  assert.deepEqual(ceiling, withoutStatementIds([lookup])[0], 'permissions boundary must grant identical fallback scope');

  const permits = (action: string, resource: string) => execution.some((s: any) =>
    s.Effect === 'Allow' && s.Action.includes(action) &&
    [s.Resource].flat().some((r: any) => {
      const pattern = (r['Fn::Sub'] as string)
        .replace('${AWS::Partition}', 'aws')
        .replace('${AWS::AccountId}', '000000000000');
      return pattern === resource;
    }));
  for (const name of permitted) {
    const root = 'arn:aws:iam::000000000000:role/MarathonPhotoDev-' + name;
    const nested = 'arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-' + name;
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
    assert.ok(!permits(action, 'arn:aws:iam::000000000000:role/database-1'));
    assert.ok(!permits(action, 'arn:aws:iam::000000000000:role/MarathonPhotoDev-Admin'));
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

test('dashboard tagging uses its exact global ARN and the approved endpoint in both identity and boundary', () => {
  const taggingActions = ['cloudwatch:TagResource', 'cloudwatch:UntagResource', 'cloudwatch:ListTagsForResource'];
  const grant = execution.find((s: any) => s.Sid === 'DashboardTagging');
  assert.deepEqual(grant, {
    Sid: 'DashboardTagging', Effect: 'Allow', Action: taggingActions,
    Resource: { 'Fn::Sub': 'arn:${AWS::Partition}:cloudwatch::${AWS::AccountId}:dashboard/MarathonPhotoDev' },
    Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } },
  });
  const template = Template.fromStack(new DevStack(new App(), 'MarathonPhotoDev', { env: { region: 'us-east-1' } })).toJSON();
  const dashboards = Object.values(template.Resources).filter((r: any) => r.Type === 'AWS::CloudWatch::Dashboard') as any[];
  assert.equal(dashboards.length, 1);
  assert.equal(dashboards[0].Properties.DashboardName, 'MarathonPhotoDev');
  assert.ok(dashboards[0].Properties.Tags.length > 0);

  // A focused local evaluator: fail if an applicable statement uses an unmodelled condition.
  // Unlike allowed(), this checks the request endpoint, denies and boundary intersection.
  const matchesRequest = (s: any, action: string, target: string, requestedRegion?: string): boolean => {
    if (!s.Action.some((a: string) => matches(a, action))) return false;
    if (![s.Resource].flat().some((r: any) => matches(concrete(r), target))) return false;
    for (const [operator, entries] of Object.entries(s.Condition ?? {}) as [string, Record<string, string>][]) {
      assert.equal(operator, 'StringEquals');
      for (const [key, expected] of Object.entries(entries)) {
        assert.equal(key, 'aws:RequestedRegion');
        if (requestedRegion !== expected) return false;
      }
    }
    return true;
  };
  const boundary = policies.ExecutionBoundary!.Statement;
  const permits = (action: string, target: string, requestedRegion?: string): boolean => {
    const applies = (s: any) => matchesRequest(s, action, target, requestedRegion);
    return ![...execution, ...boundary].some((s: any) => s.Effect === 'Deny' && applies(s))
      && execution.some((s: any) => s.Effect === 'Allow' && applies(s))
      && boundary.some((s: any) => s.Effect === 'Allow' && applies(s));
  };
  const target = 'arn:aws:cloudwatch::000000000000:dashboard/MarathonPhotoDev';
  const ceiling = boundary.find((s: any) => s.Action.includes('lambda:CreateFunction'));
  for (const action of taggingActions) {
    assert.ok(permits(action, target, 'us-east-1'));
    assert.ok(!permits(action, target, 'us-west-2'));
    assert.ok(!permits(action, target));
    assert.equal(ceiling.Action.filter((entry: string) => entry === action).length, 1);
    for (const unrelated of [
      target.replace('000000000000', '111111111111'),
      target + '-other',
      target.replace('MarathonPhotoDev', 'Unrelated'),
      target.replace('cloudwatch::', 'cloudwatch:us-east-1:'),
      'arn:aws:cloudwatch:us-east-1:000000000000:alarm:unrelated-alarm',
    ]) assert.ok(!permits(action, unrelated, 'us-east-1'), `unexpected ${action}: ${unrelated}`);
  }
  for (const action of ['cloudwatch:PutMetricAlarm', 'cloudwatch:DeleteAlarms', 'cloudwatch:PutMetricData']) {
    assert.ok(!permits(action, target, 'us-east-1'));
  }
});


test('R1 recovery lists allow only the observed Worker and DemoApi root roles in both policy layers', () => {
  const actions = ['iam:ListRolePolicies', 'iam:ListAttachedRolePolicies'];
  const names = ['Worker', 'DemoApi'];
  const root = (name: string, account = '000000000000') => `arn:aws:iam::${account}:role/MarathonPhotoDev-${name}`;
  const grant = execution.find((s: any) => s.Sid === 'RootRecoveryPolicyReads');
  assert.deepEqual(grant, {
    Sid: 'RootRecoveryPolicyReads', Effect: 'Allow', Action: actions,
    Resource: names.map(name => ({ 'Fn::Sub': 'arn:${AWS::Partition}:iam::${AWS::AccountId}:role/MarathonPhotoDev-' + name })),
  });
  const boundary = policies.ExecutionBoundary!.Statement;
  assert.deepEqual(boundary.filter((s: any) => s.Action.length === 2 && actions.every(a => s.Action.includes(a))),
    withoutStatementIds([grant]));
  const permits = (action: string, resource: string): boolean => {
    const applies = (s: any): boolean => {
      if (!s.Action.some((a: string) => matches(a, action))
        || ![s.Resource].flat().some((r: any) => matches(concrete(r), resource))) return false;
      // Matching IAM statements with conditions cannot silently become an unconditional allow.
      if (s.Condition) return false;
      return true;
    };
    return ![...execution, ...boundary].some((s: any) => s.Effect === 'Deny' && applies(s))
      && execution.some((s: any) => s.Effect === 'Allow' && applies(s))
      && boundary.some((s: any) => s.Effect === 'Allow' && applies(s));
  };
  for (const action of actions) {
    for (const name of names) assert.ok(permits(action, root(name)));
    for (const forbidden of [root('Upload'), root('Unrelated'), root('Worker', '111111111111'),
      root('Worker') + '-other', 'arn:aws:iam::000000000000:role/other/MarathonPhotoDev-Worker']) {
      assert.ok(!permits(action, forbidden), `unexpected recovery list: ${action} ${forbidden}`);
    }
    for (const name of ['Worker', 'DemoApi', 'Upload']) {
      assert.ok(permits(action, `arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-${name}`));
    }
  }
  for (const name of ['Worker', 'DemoApi', 'Upload']) {
    for (const action of ['iam:GetRole', 'iam:DeleteRole']) assert.ok(permits(action, root(name)));
    for (const action of ['iam:CreateRole', 'iam:GetRolePolicy', 'iam:PutRolePolicy', 'iam:TagRole',
      'iam:UpdateAssumeRolePolicy', 'iam:PutRolePermissionsBoundary', 'iam:DeleteRolePermissionsBoundary', 'iam:PassRole']) {
      assert.ok(!permits(action, root(name)), `unexpected root action: ${action} ${name}`);
    }
  }
});

test('execution-boundary compaction changes only optional IDs apart from the exact R1 grant', () => {
  const statements = policies.ExecutionBoundary!.Statement;
  assert.ok(statements.every((s: any) => s.Sid === undefined));
  const originalStatements = statements.filter((s: any) => !(s.Action.length === 2
    && s.Action.includes('iam:ListRolePolicies') && s.Action.includes('iam:ListAttachedRolePolicies')));
  assert.equal(originalStatements.length, 5);
  const originalAuthorization = { ...policies.ExecutionBoundary, Statement: originalStatements };
  assert.equal(createHash('sha256').update(JSON.stringify(originalAuthorization)).digest('hex'),
    '9bbbad5a9e88265d24f8ef5d9273313d94eb7154ea5d77d564a45689e3ed82c0', 'all pre-existing actions, resources, conditions, effects and order must remain exact');
});

test('mapping tag lifecycle grants only tag, untag and list on same-account us-east-1 mapping ARNs', () => {
  const tagging = execution.filter((s: any) => s.Action.includes('lambda:TagResource'));
  assert.deepEqual(tagging.map((s: any) => s.Sid).sort(), ['WorkerInfrastructure', 'WorkerMappingTagging']);
  assert.deepEqual(tagging.find((s: any) => s.Sid === 'WorkerMappingTagging'), {
    Sid: 'WorkerMappingTagging', Effect: 'Allow', Action: ['lambda:TagResource', 'lambda:UntagResource', 'lambda:ListTags'],
    Resource: { 'Fn::Sub': 'arn:${AWS::Partition}:lambda:${AWS::Region}:${AWS::AccountId}:event-source-mapping:*' },
    // These APIs do not support lambda:FunctionArn; keep the region condition only.
    Condition: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } },
  });
  assert.deepEqual(tagging.find((s: any) => s.Sid === 'WorkerInfrastructure').Resource,
    ['worker', 'upload-cleanup'].map(name => ({
      'Fn::Sub': `arn:\${AWS::Partition}:lambda:\${AWS::Region}:\${AWS::AccountId}:function:marathon-photo-dev-${name}`,
    })));

  const mappingId = '11111111-2222-4333-8444-555555555555';
  const mappingArn = `arn:aws:lambda:us-east-1:000000000000:event-source-mapping:${mappingId}`;
  for (const action of ['lambda:TagResource', 'lambda:UntagResource', 'lambda:ListTags']) {
    assert.ok(allowed(action, mappingArn));
    for (const unrelated of [
      mappingArn.replace('000000000000', '111111111111'),
      mappingArn.replace('us-east-1', 'us-west-2'),
      lambdaArn('unrelated-function'),
      'arn:aws:lambda:us-east-1:000000000000:layer:unrelated-layer:1',
    ]) assert.ok(!allowed(action, unrelated), `unexpected ${action} grant: ${unrelated}`);
  }
  for (const action of ['lambda:AddPermission', 'lambda:RemovePermission', 'lambda:InvokeFunction']) {
    assert.ok(!allowed(action, mappingArn), `unexpected mapping action: ${action}`);
  }

  const ceiling = policies.ExecutionBoundary!.Statement.find((s: any) => s.Action.includes('lambda:CreateFunction'));
  for (const action of ['lambda:TagResource', 'lambda:UntagResource', 'lambda:ListTags']) {
    assert.equal(ceiling.Action.filter((entry: string) => entry === action).length, 1);
  }
  assert.ok(ceiling.Action.every((action: string) => !action.includes('*')));
});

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
  const ceiling = policies.ExecutionBoundary!.Statement.find((s: any) =>
    s.Action.includes('lambda:CreateFunction'))!.Action;
  assert.ok(['events:PutRule', 'lambda:AddPermission', 's3:PutBucketCORS'].every(a => ceiling.includes(a)));
  // Denied actions stay outside the ceiling, so the boundary needs no duplicate denies.
  const boundaryActions = policies.ExecutionBoundary!.Statement.flatMap((s: any) => s.Action);
  assert.ok(policies.ExecutionBoundary!.Statement.every((s: any) => s.Effect === 'Allow'));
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
