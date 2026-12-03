import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { HostedSecurityAmendment } from '../lib/hosted-security';
import { ApplicationStack } from '../lib/application-stack';

test('repository-first release creates only retained immutable ECR, without an image or tasks', () => {
  const repository = Template.fromStack(new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { gatewayPhase: 'repository' })).toJSON();
  assert.deepEqual(Object.keys(repository.Parameters), ['ApprovedDevAccount', 'BootstrapVersion']);
  const entries = Object.entries(repository.Resources) as [string, any][];
  assert.equal(entries.length, 1);
  const [logicalId, resource] = entries[0]!;
  assert.equal(resource.Type, 'AWS::ECR::Repository');
  assert.equal(resource.DeletionPolicy, 'Retain');
  assert.equal(resource.UpdateReplacePolicy, 'Retain');
  assert.equal(resource.Properties.ImageTagMutability, 'IMMUTABLE');
  assert.equal(resource.Properties.ImageScanningConfiguration.ScanOnPush, true);
  for (const gatewayPhase of ['foundation', 'complete'] as const) {
    const later = Template.fromStack(new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { gatewayPhase })).toJSON();
    assert.deepEqual(later.Resources[logicalId], resource);
    assert.equal(later.Parameters.ApiDesiredCount.Default, 0);
    if (gatewayPhase === 'foundation') assert.deepEqual(later.Parameters.ApiDesiredCount.AllowedValues, ['0']);
  }
});

test('guard release is Stage1 only and keeps target checks and Stage2 prohibitions', () => {
  const stage1 = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  assert.doesNotMatch(JSON.stringify(stage1.Rules), /LOCAL_ONLY/);
  assert.match(JSON.stringify(stage1.Rules), /AWS::AccountId/);
  assert.match(JSON.stringify(stage1.Rules), /AWS::Region/);
  assert.deepEqual(stage1.Parameters.DashboardOrigin.AllowedValues, ['http://localhost:3000']);
  const stage2 = Template.fromStack(new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { frontendStage: 'stage2' })).toJSON();
  assert.match(JSON.stringify(stage2.Rules), /LOCAL_ONLY/);
  const security1 = Template.fromStack(new HostedSecurityAmendment(new App(), { webSessions: false })).toJSON();
  assert.doesNotMatch(JSON.stringify(security1.Rules), /LOCAL_ONLY/);
  assert.equal(Object.keys(security1.Resources).length, 2);
  const security2 = Template.fromStack(new HostedSecurityAmendment(new App())).toJSON();
  assert.match(JSON.stringify(security2.Rules), /LOCAL_ONLY/);
});

test('Stage1 Application guard release changes no runtime rights or resources', () => {
  const blocked = Template.fromStack(new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { runtimeIntegration: true })).toJSON();
  const released = Template.fromStack(new ApplicationStack(new App(), 'MarathonPhotoDevApplication', { runtimeIntegration: true, frontendStage: 'stage1' })).toJSON();
  assert.match(JSON.stringify(blocked.Rules), /LOCAL_ONLY/);
  assert.doesNotMatch(JSON.stringify(released.Rules), /LOCAL_ONLY/);
  delete blocked.Rules.RuntimeAmendmentLocalOnly;
  assert.deepEqual(released, blocked);
});
