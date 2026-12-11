import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { DEPLOY, DeployPipelineStack } from '../lib/deploy-pipeline-stack';

const app = new App();
const stack = new DeployPipelineStack(app);
const template = Template.fromStack(stack).toJSON();
const resources = (type: string): any[] => Object.values(template.Resources).filter((r: any) => r.Type === type);
const list = (value: any): any[] => Array.isArray(value) ? value : [value];
const role = resources('AWS::IAM::Role')[0];
const statements: any[] = role.Properties.Policies.flatMap((p: any) => p.PolicyDocument.Statement);
const allows = statements.filter(s => s.Effect === 'Allow');

test('one independent stack: the GitHub OIDC provider (optional) and one deploy role, nothing else', () => {
  assert.deepEqual(app.synth().stacks.map(s => s.stackName), ['MarathonPhotoDevDeployPipeline']);
  assert.deepEqual(Object.values(template.Resources).map((r: any) => r.Type).sort(),
    ['AWS::IAM::OIDCProvider', 'AWS::IAM::Role']);
  assert.equal(resources('AWS::IAM::OIDCProvider')[0].Condition, 'CreateGitHubOidcProvider');
  assert.deepEqual(resources('AWS::IAM::OIDCProvider')[0].Properties.ClientIdList, ['sts.amazonaws.com']);
  assert.doesNotMatch(JSON.stringify(template), /Fn::ImportValue|Custom::|AWS::Lambda/);
  assert.ok(template.Rules.ApprovedDevelopmentTarget);
});

test('reject unapproved stack identity, region and synthesizer overrides', () => {
  assert.throws(() => new DeployPipelineStack(new App(), 'Other'), /fixed/);
  assert.throws(() => new DeployPipelineStack(new App(), undefined, { env: { region: 'eu-west-1' } }), /fixed/);
  assert.throws(() => new DeployPipelineStack(new App(), undefined, { stackName: 'Other' }), /fixed/);
});

test('only a job in the protected hosted-dev environment of this repository can assume the role', () => {
  assert.equal(role.Properties.RoleName, 'MarathonPhotoDev-GitHubDeploy');
  assert.equal(role.Properties.MaxSessionDuration, 7200);
  const trust = role.Properties.AssumeRolePolicyDocument.Statement;
  assert.equal(trust.length, 1);
  assert.equal(trust[0].Action, 'sts:AssumeRoleWithWebIdentity');
  assert.deepEqual(trust[0].Condition, { StringEquals: {
    'token.actions.githubusercontent.com:aud': 'sts.amazonaws.com',
    'token.actions.githubusercontent.com:sub': 'repo:nabilazahraa@78802762/marathon-photo-saas@1461280462:environment:hosted-dev',
  } });
  assert.ok(trust[0].Principal.Federated['Fn::If']);
});

test('permissions are exactly the deploy tool needs: no wildcard actions, mutations scoped to named resources', () => {
  for (const s of allows) for (const a of list(s.Action)) assert.doesNotMatch(a, /\*/);
  const wildcard = allows.filter(s => list(s.Resource).includes('*')).flatMap(s => list(s.Action)).sort();
  assert.deepEqual(wildcard, ['amplifygen3:CreateSourceUpload', 'amplifygen3:GetSourceUpload', 'ecs:DescribeTaskDefinition']);
  const actions = allows.flatMap(s => list(s.Action));
  for (const forbidden of [/^iam:(?!PassRole$)/, /^cloudformation:(UpdateStack|CreateStack|DeleteStack)$/, /^ecs:(Update|Run|Register)/,
    /^rds:/, /^s3:/, /^secretsmanager:/, /^ssm:/, /^lambda:/, /^ses:/, /EnvironmentVariables$/, /^ecr:BatchDeleteImage$/]) {
    assert.ok(!actions.some(a => forbidden.test(a)), String(forbidden));
  }
  const create = allows.find(s => s.Sid === 'ApiChangeSetCreate');
  assert.deepEqual(create.Resource, 'arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevHostedRuntime/*');
  assert.deepEqual(create.Condition.StringLike['cloudformation:ChangeSetName'], ['deploy-api-*', 'deploy-rollback-*']);
  assert.equal(create.Condition.StringEquals['cloudformation:RoleArn'],
    'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-HostedExecution');
  const execute = allows.find(s => s.Sid === 'ApiChangeSetExecute');
  assert.deepEqual(execute.Condition.StringLike['cloudformation:ChangeSetName'], ['deploy-api-*', 'deploy-rollback-*']);
  const pass = allows.find(s => s.Sid === 'PassHostedExecutionRole');
  assert.deepEqual(pass.Condition, { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } });
  assert.equal(allows.find(s => s.Sid === 'WebRollback').Resource,
    'arn:aws:amplifygen3:us-east-1:089296488629:app/marathon-photo-dev-web/environment/production/alias/production');
  assert.equal(allows.find(s => s.Sid === 'ApiImagePublish').Resource,
    'arn:aws:ecr:us-east-1:089296488629:repository/marathon-photo-dev-api');
  const importDeny = statements.find(s => s.Sid === 'NoResourceImport');
  assert.deepEqual(importDeny.Condition, { Null: { 'cloudformation:ImportResourceTypes': 'false' } });
  assert.deepEqual(execute.Resource, ['arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevHostedRuntime/*',
    'arn:aws:cloudformation:us-east-1:089296488629:changeSet/deploy-api-*/*',
    'arn:aws:cloudformation:us-east-1:089296488629:changeSet/deploy-rollback-*/*']);
  assert.equal(template.Parameters.DeploymentApprovalReference.AllowedPattern.includes('#'), false);
  const deny = statements.find(s => s.Sid === 'NoUnrelatedMutation');
  for (const a of ['amplifygen3:ListEnvironmentVariables', 'amplifygen3:PutEnvironmentVariables', 'ecr:BatchDeleteImage', 'cloudformation:UpdateStack']) {
    assert.ok(list(deny.Action).includes(a), a);
  }
  assert.equal(DEPLOY.environment, 'hosted-dev');
});
