import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { SesStack, sesEnvironmentKeys } from '../lib/ses-stack';

const app = new App();
const stack = new SesStack(app);
const template = Template.fromStack(stack).toJSON();
const resources = (type: string): any[] => Object.values(template.Resources).filter((r: any) => r.Type === type);
const statements = (type: string): any[] => resources(type).flatMap(r => r.Properties.PolicyDocument.Statement);
const list = (value: any): any[] => Array.isArray(value) ? value : [value];

test('SES entry point is one independent development stack with no runtime, identity verification or DNS mutations', () => {
  const assembly = app.synth();
  assert.deepEqual(assembly.stacks.map(s => s.stackName), ['MarathonPhotoDevSes']);
  assert.equal(stack.region, 'us-east-1');
  assert.equal(template.Parameters.IdentityMode.Default, 'existing-email');
  assert.equal(template.Parameters.SendingEnabled.Default, 'false');
  assert.deepEqual(template.Parameters.IdentityMode.AllowedValues, ['existing-email', 'new-domain']);
  assert.equal(resources('AWS::SES::EmailIdentity').length, 1);
  assert.equal(resources('AWS::SES::EmailIdentity')[0].Condition, 'CreateDomainIdentity');
  for (const r of Object.values(template.Resources) as any[]) {
    assert.doesNotMatch(r.Type, /AWS::(ECS|Lambda|Route53|ApiGateway|Cognito)|Custom::/);
  }
  assert.doesNotMatch(JSON.stringify(template), /Fn::ImportValue|HostedRuntime|MARATHON_APP_DSN/);
  assert.ok(template.Rules.ApprovedDevelopmentTarget);
  assert.ok(template.Rules.DedicatedDomainRequired);
});

test('reject unapproved stack identity, region and synthesizer overrides', () => {
  assert.throws(() => new SesStack(new App(), 'Other'), /fixed/);
  assert.throws(() => new SesStack(new App(), undefined, { env: { region: 'eu-west-1' } }), /fixed/);
  assert.throws(() => new SesStack(new App(), undefined, { stackName: 'Other' }), /fixed/);
});

test('private sender is a NoEcho deployment parameter and only enters the secret and scoped IAM statements', () => {
  assert.equal(template.Parameters.SenderAddress.NoEcho, true);
  assert.equal(template.Parameters.SenderAddress.Default, undefined);
  assert.deepEqual(sesEnvironmentKeys, ['MARATHON_EMAIL_SENDER_ADDRESS', 'MARATHON_SES_CONFIGURATION_SET']);
  const secret = resources('AWS::SecretsManager::Secret')[0];
  assert.ok(secret.Properties.KmsKeyId);
  assert.match(JSON.stringify(secret.Properties.SecretString), /MARATHON_EMAIL_SENDER_ADDRESS.*SenderAddress/);
  assert.match(JSON.stringify(secret.Properties.SecretString), /MARATHON_SES_CONFIGURATION_SET/);
  assert.doesNotMatch(JSON.stringify(template.Outputs), /SenderAddress|SecretString/);
  assert.doesNotMatch(JSON.stringify(resources('AWS::CloudWatch::Alarm')), /SenderAddress|@/);
  const pattern = new RegExp(`^(?:${template.Parameters.SenderAddress.AllowedPattern})$(?![\\s\\S])`);
  assert.ok(pattern.test('sender@example.invalid'));
  for (const invalid of ['Person <sender@example.invalid>', 'sender@example.invalid\nBcc: victim@example.invalid', 'a@b.invalid\n']) assert.ok(!pattern.test(invalid));
});

test('configuration enforces TLS and native bounce/complaint suppression with reputation metrics', () => {
  const config = resources('AWS::SES::ConfigurationSet')[0];
  assert.deepEqual(config.Properties.SuppressionOptions.SuppressedReasons, ['BOUNCE', 'COMPLAINT']);
  assert.deepEqual(config.Properties.ReputationOptions, { ReputationMetricsEnabled: true });
  assert.deepEqual(config.Properties.DeliveryOptions, { TlsPolicy: 'REQUIRE' });
  assert.equal(config.DeletionPolicy, 'Retain');
  assert.deepEqual(config.Properties.SendingOptions.SendingEnabled, { 'Fn::If': ['EnableSending', true, false] });
  const destination = resources('AWS::SES::ConfigurationSetEventDestination')[0];
  assert.deepEqual(destination.Properties.EventDestination.MatchingEventTypes, ['bounce', 'complaint']);
  assert.equal(destination.Properties.EventDestination.Enabled, true);
  assert.ok(destination.DependsOn.some((d: string) => /FeedbackPolicy/.test(d)));
  assert.equal(destination.DeletionPolicy, 'Retain');
});

test('future domain uses Easy DKIM 2048, default set and fail-closed custom MAIL FROM with manual DNS outputs', () => {
  const identity = resources('AWS::SES::EmailIdentity')[0];
  assert.deepEqual(identity.Properties.DkimAttributes, { SigningEnabled: true });
  assert.deepEqual(identity.Properties.DkimSigningAttributes, { NextSigningKeyLength: 'RSA_2048_BIT' });
  assert.equal(identity.Properties.MailFromAttributes.BehaviorOnMxFailure, 'REJECT_MESSAGE');
  assert.match(JSON.stringify(identity.Properties.MailFromAttributes.MailFromDomain), /bounce\./);
  assert.ok(identity.Properties.ConfigurationSetAttributes.ConfigurationSetName);
  assert.equal(identity.Properties.FeedbackAttributes.EmailForwardingEnabled, false);
  for (const name of ['DkimCname1', 'DkimCname2', 'DkimCname3', 'MailFromMx', 'MailFromSpf']) {
    assert.equal(template.Outputs[name].Condition, 'CreateDomainIdentity');
  }
  assert.match(JSON.stringify(template.Outputs.MailFromSpf), /v=spf1 include:amazonses.com ~all/);
  assert.match(JSON.stringify(template.Outputs.MailFromMx), /feedback-smtp.us-east-1.amazonses.com/);
});

test('SNS feedback is customer-key encrypted and only the approved SES configuration may publish', () => {
  assert.equal(resources('AWS::SNS::Topic').length, 1);
  assert.ok(resources('AWS::SNS::Topic')[0].Properties.KmsMasterKeyId);
  for (const key of resources('AWS::KMS::Key')) assert.equal(key.Properties.EnableKeyRotation, true);
  const sesGrant = resources('AWS::KMS::Key').flatMap(k => k.Properties.KeyPolicy.Statement)
    .find((s: any) => s.Sid === 'SesFeedbackEncryption');
  assert.deepEqual(sesGrant.Principal, { Service: 'ses.amazonaws.com' });
  assert.deepEqual(sesGrant.Action, ['kms:GenerateDataKey', 'kms:Decrypt']);
  assert.ok(sesGrant.Condition.StringEquals['aws:SourceAccount']);
  assert.match(JSON.stringify(sesGrant.Condition.StringEquals['aws:SourceArn']), /configuration-set/);
  const publish = statements('AWS::SNS::TopicPolicy').find(s => s.Sid === 'OnlyLoginConfigurationPublishes');
  assert.deepEqual(publish.Principal, { Service: 'ses.amazonaws.com' });
  assert.deepEqual(publish.Condition, sesGrant.Condition);
  assert.ok(statements('AWS::SNS::TopicPolicy').some(s => s.Effect === 'Deny' && s.Condition.Bool?.['aws:SecureTransport'] === 'false'));
});

test('feedback subscriber cannot be email, HTTP, another queue or account; only the nominated operator reads it', () => {
  const subscription = resources('AWS::SNS::Subscription')[0];
  assert.equal(subscription.Properties.Protocol, 'sqs');
  assert.equal(subscription.Properties.RawMessageDelivery, true);
  assert.equal(resources('AWS::SNS::Subscription').length, 1);
  const policies = statements('AWS::SNS::TopicPolicy');
  assert.deepEqual(policies.find(s => s.Sid === 'QueueProtocolOnly').Condition, { StringNotEquals: { 'sns:Protocol': 'sqs' } });
  assert.ok(policies.find(s => s.Sid === 'ExactPrivateQueueOnly').Condition.StringNotEquals['sns:Endpoint']);
  const queue = resources('AWS::SQS::Queue')[0];
  assert.equal(queue.Properties.SqsManagedSseEnabled, true);
  assert.equal(queue.Properties.MessageRetentionPeriod, 86400);
  const sqsPolicies = statements('AWS::SQS::QueuePolicy');
  assert.deepEqual(sqsPolicies.find(s => s.Sid === 'RestrictPrivateFeedbackReads').Condition,
    { ArnNotEquals: { 'aws:PrincipalArn': { Ref: 'FeedbackOperatorRoleArn' } } });
  assert.ok(sqsPolicies.find(s => s.Sid === 'SameAccountFeedbackOperatorOnly').Condition.StringNotEquals['aws:PrincipalAccount']);
  const delivery = sqsPolicies.find(s => s.Effect === 'Allow');
  assert.deepEqual(delivery.Principal, { Service: 'sns.amazonaws.com' });
  assert.ok(delivery.Condition.ArnEquals['aws:SourceArn']);
  assert.ok(delivery.Condition.StringEquals['aws:SourceAccount']);
});

test('alarms cover both AWS reputation thresholds and feedback failures/backlog without participant data', () => {
  const alarms = resources('AWS::CloudWatch::Alarm');
  assert.equal(alarms.length, 4);
  for (const [metric, threshold] of [['Reputation.BounceRate', 0.05], ['Reputation.ComplaintRate', 0.001]] as const) {
    const alarm = alarms.find(a => a.Properties.MetricName === metric).Properties;
    assert.equal(alarm.Threshold, threshold);
    assert.equal(alarm.Namespace, 'AWS/SES');
    assert.equal(alarm.Statistic, 'Maximum');
    assert.deepEqual(alarm.Dimensions, [{ Name: 'ses:configuration-set', Value: { Ref: 'LoginConfiguration' } }]);
    assert.equal(alarm.ComparisonOperator, 'GreaterThanOrEqualToThreshold');
  }
  for (const alarm of alarms) {
    assert.equal(alarm.Properties.AlarmActions.length, 1);
    assert.match(JSON.stringify(alarm.Properties.AlarmActions), /MarathonPhotoDev-Alerts-v1/);
    assert.doesNotMatch(JSON.stringify(alarm.Properties.AlarmActions), /Feedback/);
  }
});

test('unattached send policy scopes sender, region, identity and configuration and denies alternate APIs', () => {
  for (const policy of resources('AWS::IAM::ManagedPolicy')) {
    for (const key of ['Roles', 'Users', 'Groups']) assert.equal(policy.Properties[key], undefined);
  }
  const sends = statements('AWS::IAM::ManagedPolicy').filter(s => s.Effect === 'Allow' && list(s.Action).includes('ses:SendEmail'));
  assert.equal(sends.length, 1);
  assert.equal(sends[0].Resource.length, 2);
  assert.deepEqual(sends[0].Condition, { StringEquals: { 'ses:FromAddress': { Ref: 'SenderAddress' }, 'aws:RequestedRegion': 'us-east-1' } });
  const all = statements('AWS::IAM::ManagedPolicy');
  assert.ok(all.some(s => s.Sid === 'DenyOtherSendingResources' && s.NotResource.length === 2));
  assert.ok(all.some(s => s.Sid === 'DenyOtherSenders' && s.Condition.StringNotEquals['ses:FromAddress']));
  assert.ok(all.some(s => s.Effect === 'Deny' && list(s.Action).includes('ses:SendRawEmail')));
  for (const allow of all.filter(s => s.Effect === 'Allow')) assert.ok(!list(allow.Resource).includes('*'));
  const decrypt = all.find(s => list(s.Action).includes('kms:Decrypt'));
  assert.equal(decrypt.Condition.StringEquals['kms:ViaService'], 'secretsmanager.us-east-1.amazonaws.com');
  assert.ok(decrypt.Condition.StringEquals['kms:EncryptionContext:SecretARN']);
});
