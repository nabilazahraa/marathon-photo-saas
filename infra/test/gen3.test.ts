import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { HostedWebSessionsStack } from '../lib/hosted-web-sessions';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { StorageStack } from '../lib/storage-stack';
import { gen3Origin } from '../lib/runtime-origin';

test('Gen3 frontend reuses retained session resources, supplies bounded roles from creation, and has no backend', () => {
  const legacy = Template.fromStack(new HostedWebSessionsStack(new App())).toJSON();
  const candidate = Template.fromStack(new HostedWebSessionsStack(new App(), { gen3: true })).toJSON();
  for (const [id, resource] of Object.entries(legacy.Resources) as [string, any][]) {
    if (['AWS::DynamoDB::Table', 'AWS::KMS::Key'].includes(resource.Type)) assert.deepEqual(candidate.Resources[id], resource);
  }
  const app = candidate.Resources.Gen3App.Properties;
  assert.equal(app.Backend, undefined); assert.equal(app.SourceConfig, undefined);
  assert.equal(app.ProductionEnvironment.EnvironmentRolePermissionMode, 'FULL');
  assert.equal(app.PreviewEnvironment.EnvironmentRolePermissionMode, 'SCOPED');
  assert.equal(app.ProductionEnvironment.Web.AccessLogConfig.CloudWatchLogsConfig.Status, 'DISABLED');
  assert.equal(app.ProductionEnvironment.Web.AccessLogConfig.S3Config.SamplingRate, 0);
  assert.equal(app.ProductionEnvironment.WafLogConfigs[0].CloudWatchLogsConfig.Status, 'DISABLED');
  assert.equal(app.ProductionEnvironment.EnvironmentVariables.some((e: any) => e.Key === 'MARATHON_COGNITO_CLIENT_SECRET'), false);
  assert.deepEqual(app.ProductionEnvironment.EnvironmentVariables[0], { 'Fn::If': ['HasHostedOrigin', {
    Key: 'MARATHON_WEB_ORIGIN', Value: { Ref: 'HostedOrigin' }, Type: 'PLAINTEXT', Scope: 'ALL',
  }, { Ref: 'AWS::NoValue' }] });
  const resources = Object.values(candidate.Resources) as any[];
  assert.ok(resources.every(r => /AWS::(IAM::|KMS::|DynamoDB::|AmplifyGen3::)/.test(r.Type)));
  const roles = resources.filter(r => r.Type === 'AWS::IAM::Role').map(r => r.Properties);
  assert.equal(roles.length, 2);
  for (const role of roles) {
    assert.ok(role.PermissionsBoundary); assert.equal(role.ManagedPolicyArns, undefined);
    const trust = role.AssumeRolePolicyDocument.Statement[0];
    assert.equal(trust.Principal.Service, 'amplifygen3.amazonaws.com');
    assert.match(JSON.stringify(trust.Condition), /aws:SourceAccount.*aws:SourceArn/);
    assert.doesNotMatch(JSON.stringify(trust), /environment\/\*/);
  }
  const prod = roles.find(r => r.RoleName === 'MarathonPhotoDev-Gen3Web');
  const statements = prod.Policies[0].PolicyDocument.Statement;
  const actions = statements.flatMap((s: any) => s.Action);
  assert.deepEqual(actions.sort(), ['dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:DeleteItem', 'kms:Decrypt', 'kms:GenerateDataKey',
    'secretsmanager:GetSecretValue', 'logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents',
    'amplifygen3:ResetCache', 'amplifygen3:StartCacheRevalidation'].sort());
  assert.equal(resources.filter(r => r.Type === 'AWS::IAM::ManagedPolicy').length, 0);
  for (const s of statements) assert.notEqual(s.Resource, '*');
  const preview = roles.find(r => r.RoleName === 'MarathonPhotoDev-Gen3Preview');
  assert.equal(preview.Policies[0].PolicyDocument.Statement[0].Effect, 'Deny');
  assert.doesNotMatch(JSON.stringify(candidate), /PowerUserAccess|AdministratorAccess|AWS::Lambda|AWS::RDS|AWS::Cognito/);
  assert.doesNotMatch(JSON.stringify(candidate.Rules), /LOCAL_ONLY/);
  assert.deepEqual(candidate.Rules.DevelopmentDeploymentOnly.Assertions, [
    { Assert: { 'Fn::Equals': [{ Ref: 'AWS::AccountId' }, { Ref: 'ApprovedDevAccount' }] }, AssertDescription: 'Exact approved account' },
    { Assert: { 'Fn::Equals': [{ Ref: 'AWS::Region' }, 'us-east-1'] }, AssertDescription: 'Development frontend is restricted to us-east-1' },
  ]);
  assert.match(JSON.stringify(legacy.Rules), /LOCAL_ONLY/);
});

test('adding hosted CORS changes only the existing Gateway API and originals CORS; keeps localhost and all runtime resources', () => {
  const origin = 'https://marathon-photo-dev-web.amplify.app';
  for (const kind of ['api', 'storage']) {
    const template = (extra: boolean) => Template.fromStack(kind === 'api' ? new HostedRuntimeStack(new App(), undefined,
      extra ? { additionalDashboardOrigin: origin } : {}) : new StorageStack(new App(), undefined,
      extra ? { hostedUploadOrigin: origin } : {})).toJSON();
    const before = template(false); const after = template(true);
    const ids = Object.keys(before.Resources);
    assert.deepEqual(Object.keys(after.Resources), ids);
    const changed = ids.filter(id => JSON.stringify(before.Resources[id]) !== JSON.stringify(after.Resources[id]));
    assert.deepEqual(changed, [kind === 'api' ? 'HttpApi' : 'Originals63BA965B']);
    const serialized = JSON.stringify(after.Resources[changed[0]!]);
    assert.ok(serialized.includes(origin));
    assert.ok(serialized.includes(kind === 'api' ? 'DashboardOrigin' : 'UploadOrigin'));
    // Removing only the newly appended exact origin restores the complete original template.
    assert.deepEqual(JSON.parse(JSON.stringify(after).replaceAll(',"' + origin + '"', '')), before);
  }
  for (const invalid of ['https://*.amplify.app', 'https://x.amplify.app/', 'http://x.amplify.app', 'https://x.example.invalid']) assert.throws(() => gen3Origin(invalid));
});

test('P6-010/P6-012: the website accepts only the known web and API origins', () => {
  const params = Template.fromStack(new HostedWebSessionsStack(new App(), { gen3: true })).toJSON().Parameters;
  const accepts = (name: string, value: string) => new RegExp(params[name].AllowedPattern).test(value);
  for (const ok of ['https://api.fotosho.co', 'https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com']) assert.ok(accepts('ApiOrigin', ok), ok);
  for (const bad of ['http://api.fotosho.co', 'https://api.fotosho.co/', 'https://api.fotosho.co.invalid',
    'https://xapi.fotosho.co', 'https://fotosho.co', 'https://api.fotosho.com']) assert.equal(accepts('ApiOrigin', bad), false, bad);
  for (const ok of ['https://fotosho.co', 'https://marathon-photo-dev-web.amplify.app', '']) assert.ok(accepts('HostedOrigin', ok), ok);
  assert.equal(accepts('HostedOrigin', 'https://api.fotosho.co'), false);
});
