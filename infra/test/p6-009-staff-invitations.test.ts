import assert from 'node:assert/strict';
import { test } from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { ApplicationStack } from '../lib/application-stack';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';

// P6-009: staff provisioning exists only in the live configuration, whose synth must equal
// the P6-009 release templates (p6-001-release.test.ts). Historical and scaffold stacks stay
// without the Cognito grant and without the switches.
test('P6-009 non-live stacks carry no Cognito grant and no staff switches', () => {
  const runtime = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  assert.doesNotMatch(JSON.stringify(runtime), /MARATHON_STAFF_|cognito-idp:Admin/);
  for (const props of [{}, { runtimeIntegration: true, frontendStage: 'stage1' as const }]) {
    const application = Template.fromStack(new ApplicationStack(new App(), 'MarathonPhotoDevApplication', props)).toJSON();
    assert.doesNotMatch(JSON.stringify(application), /cognito-idp|StaffProvisioning/);
  }
});
