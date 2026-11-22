import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bootstrapPlan, securityPolicies } from '../lib/bootstrap-plan';

const { foundation, bootstrap } = bootstrapPlan();
const policies = securityPolicies();
const execution = Object.entries(policies).filter(([name]) => name.startsWith('ExecutionPermissions'))
  .flatMap(([, doc]) => doc.Statement);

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
  assert.deepEqual(policies.ExecutionBoundary!.Statement.filter((s: any) => s.Action.includes('iam:PassRole')), runtimePass);
  const create = execution.find((s: any) => s.Action.includes('iam:CreateRole'));
  assert.equal(create.Resource.length, 3);
  assert.match(JSON.stringify(create.Condition.ArnEquals['iam:PermissionsBoundary']), /RuntimeBoundary/);
  assert.ok(execution.some((s: any) => s.Effect === 'Deny' && s.Action.includes('iam:DeleteRolePermissionsBoundary')));
  assert.ok(!deployment.some((s: any) => s.Action.includes('cloudformation:DeleteStack')));
  assert.match(JSON.stringify(deployment[0].Resource), /stack\/MarathonPhotoDev\/\*/);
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
});
