import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { ApplicationStack } from '../lib/application-stack';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';

// P5-007: entitled original downloads on the hosted development stack. The download role
// lives in SecurityFoundation (owner decision, 11 December 2026); the API role may assume it
// and the API task names it. p6-001-release.test.ts holds the CDK synth to these templates.
const release = resolve(__dirname, '../../operations/p5-007/release');
const read = (stack: string): any => JSON.parse(readFileSync(resolve(release, `${stack}.release.template.json`), 'utf8'));
const actions = (s: any): string[] => (Array.isArray(s.Action) ? s.Action : [s.Action]);
const list = (value: any): any[] => (Array.isArray(value) ? value : [value]);
const ACCOUNT = '089296488629';
// apps/api settings.download_role accepts only this exact ARN.
const API_PATTERN = /^arn:aws:iam::[0-9]{12}:role\/marathon-photo\/dev\/MarathonPhotoDev-Download$/;

function resolveArn(value: any): string {
  if (typeof value === 'string') return value;
  if (value['Fn::Sub']) return value['Fn::Sub'].replace('${AWS::Partition}', 'aws').replace('${AWS::AccountId}', ACCOUNT);
  if (value['Fn::Join']) {
    return value['Fn::Join'][1].map((part: any) => (typeof part === 'string' ? part
      : part.Ref === 'AWS::Partition' ? 'aws' : part.Ref === 'AWS::AccountId' ? ACCOUNT : '?')).join('');
  }
  if (value['Fn::GetAtt']) return `GetAtt:${value['Fn::GetAtt'][0]}`;
  return '?';
}

test('P5-007 download role reads only originals, trusts only the API role and is bounded', () => {
  const foundation = read('SecurityFoundation');
  const role = foundation.Resources.DownloadRole;
  assert.equal(role.Type, 'AWS::IAM::Role');
  const p = role.Properties;
  assert.match(`arn:aws:iam::${ACCOUNT}:role${p.Path}${p.RoleName}`, API_PATTERN);
  assert.deepEqual(p.PermissionsBoundary, { Ref: 'RuntimeBoundary' });
  assert.equal(p.MaxSessionDuration, 3600);
  assert.deepEqual(p.Tags, [
    { Key: 'env', Value: 'dev' }, { Key: 'project', Value: 'marathon-photo' }, { Key: 'task', Value: 'P5-007' },
  ]);
  assert.deepEqual(p.ManagedPolicyArns, undefined);
  assert.equal(p.ManagedPolicyArns, undefined);
  const trust = p.AssumeRolePolicyDocument.Statement;
  assert.equal(trust.length, 1);
  assert.deepEqual(actions(trust[0]), ['sts:AssumeRole']);
  assert.equal(trust[0].Effect, 'Allow');
  assert.deepEqual(Object.keys(trust[0].Principal), ['AWS']);
  assert.equal(resolveArn(trust[0].Principal.AWS), `arn:aws:iam::${ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-DemoApi`);
  assert.equal(p.Policies.length, 1);
  const grants = p.Policies[0].PolicyDocument.Statement;
  assert.equal(grants.length, 1);
  assert.equal(grants[0].Effect, 'Allow');
  assert.deepEqual(actions(grants[0]), ['s3:GetObject']);
  assert.deepEqual(grants[0].Resource, { 'Fn::Join': ['', [{ 'Fn::ImportValue': 'MarathonPhotoDev:Storage:v1:OriginalsBucketArn' }, '/originals/*']] });
  assert.equal(grants[0].Condition, undefined);
  assert.deepEqual(foundation.Outputs, { DownloadRoleArn: { Value: { 'Fn::GetAtt': ['DownloadRole', 'Arn'] } } });
});

test('P5-007 RuntimeBoundary lets the runtime assume exactly the upload and download roles', () => {
  const resources = read('SecurityFoundation').Resources;
  const boundary = resources.RuntimeBoundary.Properties.PolicyDocument.Statement;
  const assume = boundary.filter((s: any) => actions(s).some(a => a.startsWith('sts:')));
  assert.equal(assume.length, 1);
  assert.equal(assume[0].Sid, 'OnlyUploadAndDownloadAssumption');
  assert.deepEqual(actions(assume[0]), ['sts:AssumeRole']);
  assert.deepEqual(list(assume[0].Resource).map(resolveArn), [
    `arn:aws:iam::${ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Upload`,
    `arn:aws:iam::${ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Download`,
  ]);
  // The deployment and execution ceilings do not gain the download role: only the operator's
  // SecurityFoundation update can create or change it.
  for (const name of ['ExecutionBoundary', 'DeploymentBoundary', 'ExecutionPermissions1', 'ExecutionPermissions2', 'ExecutionPermissions3']) {
    assert.doesNotMatch(JSON.stringify(resources[name]), /Download/, name);
  }
});

test('P5-007 API role assumes the download role but still cannot read originals itself', () => {
  const statements = read('Application').Resources.DemoApiRoleDefaultPolicy5BF8A044.Properties.PolicyDocument.Statement;
  const assume = statements.filter((s: any) => actions(s).includes('sts:AssumeRole'));
  assert.equal(assume.length, 1);
  assert.deepEqual(list(assume[0].Resource).map(resolveArn), [
    'GetAtt:UploadRole66CFAE20', `arn:aws:iam::${ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Download`,
  ]);
  const denies = statements.filter((s: any) => s.Effect === 'Deny' && actions(s).includes('s3:GetObject'));
  assert.equal(denies.length, 1);
  assert.deepEqual(actions(denies[0]), ['s3:GetObject', 's3:GetObjectVersion']);
  assert.match(JSON.stringify(denies[0].Resource), /OriginalsBucketArn.*\/originals\/\*/);
  const reads = statements.filter((s: any) => s.Effect === 'Allow' && actions(s).includes('s3:GetObject'));
  assert.doesNotMatch(JSON.stringify(reads), /originals/);
  assert.equal(Object.values(read('Application').Resources).filter((r: any) =>
    r.Type === 'AWS::IAM::Role' && /Download/.test(JSON.stringify(r))).length, 0);
});

test('P5-007 API task names the download role; the initializer does not', () => {
  const resources = read('HostedRuntime').Resources;
  const api = resources.ApiTask.Properties.ContainerDefinitions[0].Environment;
  const names = api.map((e: any) => e.Name);
  assert.equal(names.filter((n: string) => n === 'MARATHON_DOWNLOAD_ROLE_ARN').length, 1);
  assert.equal(names.indexOf('MARATHON_DOWNLOAD_ROLE_ARN'), names.indexOf('MARATHON_UPLOAD_ROLE_ARN') + 1);
  assert.match(resolveArn(api.find((e: any) => e.Name === 'MARATHON_DOWNLOAD_ROLE_ARN').Value), API_PATTERN);
  assert.doesNotMatch(JSON.stringify(resources.InitializationTask), /DOWNLOAD/);
  const previous = read('HostedRuntime').Parameters.Phase4PreviousApiTaskArn;
  assert.deepEqual(previous.AllowedValues, [`arn:aws:ecs:us-east-1:${ACCOUNT}:task-definition/marathon-photo-dev-api:5`]);
});

test('P5-007 changes nothing outside the live configuration', () => {
  const app = Template.fromStack(new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { runtimeIntegration: true })).toJSON();
  assert.doesNotMatch(JSON.stringify(app), /Download/);
  const runtime = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  assert.doesNotMatch(JSON.stringify(runtime), /DOWNLOAD/);
});
