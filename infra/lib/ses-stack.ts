import {
  ArnFormat, Aws, CfnCondition, CfnOutput, CfnParameter, CfnRule, Duration, Fn,
  RemovalPolicy, Stack, StackProps, Tags,
  aws_cloudwatch as cloudwatch, aws_cloudwatch_actions as actions, aws_iam as iam,
  aws_kms as kms, aws_secretsmanager as secretsmanager, aws_ses as ses,
  aws_sns as sns, aws_sqs as sqs,
} from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { RestrictedDevelopmentSynthesizer } from './stack-contracts';

// Confirmed against Settings and the merged P4-P6 contract. No backend code changes.
export const sesEnvironmentKeys = ['MARATHON_EMAIL_SENDER_ADDRESS', 'MARATHON_SES_CONFIGURATION_SET'] as const;

/** Separate development foundation. No role attachment, runtime mutation, DNS or mail send. */
export class SesStack extends Stack {
  constructor(scope: Construct, id = 'MarathonPhotoDevSes', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevSes' || (props.stackName && props.stackName !== id)
      || (props.env?.region && props.env.region !== 'us-east-1') || props.synthesizer) {
      throw new Error('SES stack identity, region and synthesizer are fixed');
    }
    super(scope, id, { ...props, stackName: id, env: { ...props.env, region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    for (const [key, value] of Object.entries({ project: 'marathon-photo', env: 'dev', task: 'P4-006' })) Tags.of(this).add(key, value);
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    const approval = new CfnParameter(this, 'DeploymentApprovalReference', { type: 'String', minLength: 1, maxLength: 120,
      allowedPattern: '[A-Za-z0-9_:/#.-]+', description: 'Non-sensitive reference to recorded production_aws decision; a reference is not approval.' });
    const sender = new CfnParameter(this, 'SenderAddress', { type: 'String', noEcho: true, minLength: 3, maxLength: 254,
      allowedPattern: '[^@\\s<>\"\x27,;]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}',
      description: 'Plain verified sender, provided privately at deployment; never context, command line, source or evidence.' });
    const mode = new CfnParameter(this, 'IdentityMode', { type: 'String', default: 'existing-email', allowedValues: ['existing-email', 'new-domain'] });
    const domain = new CfnParameter(this, 'SenderDomain', { type: 'String', default: 'unused.invalid',
      allowedPattern: '(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+',
      description: 'Future dedicated domain, required only for new-domain mode. No Route53 changes are made.' });
    const configurationName = new CfnParameter(this, 'ConfigurationSetName', { type: 'String',
      default: 'marathon-photo-dev-login', allowedPattern: '[A-Za-z0-9_-]{1,64}' });
    const enabled = new CfnParameter(this, 'SendingEnabled', { type: 'String', default: 'false', allowedValues: ['false', 'true'],
      description: 'Keep false until the identity default, suppression and monitoring are verified under recorded approval.' });
    const operator = new CfnParameter(this, 'FeedbackOperatorRoleArn', { type: 'String',
      allowedPattern: 'arn:aws:iam::[0-9]{12}:role/[A-Za-z0-9_+=,.@/-]+',
      description: 'Approved same-account role permitted to inspect private feedback; never a recipient email.' });
    new CfnRule(this, 'ApprovedDevelopmentTarget', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved development account only.' },
      { assert: Fn.conditionEquals(Aws.REGION, 'us-east-1'), assertDescription: 'SES development region is us-east-1.' },
    ] });
    const createDomain = new CfnCondition(this, 'CreateDomainIdentity', { expression: Fn.conditionEquals(mode.valueAsString, 'new-domain') });
    new CfnRule(this, 'DedicatedDomainRequired', { ruleCondition: Fn.conditionEquals(mode.valueAsString, 'new-domain'), assertions: [
      { assert: Fn.conditionNot(Fn.conditionEquals(domain.valueAsString, 'unused.invalid')), assertDescription: 'Supply the purchased dedicated domain.' },
    ] });
    const configuration = new ses.CfnConfigurationSet(this, 'LoginConfiguration', {
      name: configurationName.valueAsString, reputationOptions: { reputationMetricsEnabled: true },
      suppressionOptions: { suppressedReasons: ['BOUNCE', 'COMPLAINT'] },
      sendingOptions: { sendingEnabled: Fn.conditionIf(new CfnCondition(this, 'EnableSending', {
        expression: Fn.conditionEquals(enabled.valueAsString, 'true'),
      }).logicalId, true, false) }, deliveryOptions: { tlsPolicy: 'REQUIRE' },
    });
    configuration.applyRemovalPolicy(RemovalPolicy.RETAIN);
    const sesArn = (resource: string, name: string) => this.formatArn({ service: 'ses', resource,
      resourceName: name, arnFormat: ArnFormat.SLASH_RESOURCE_NAME });
    const configurationArn = sesArn('configuration-set', configuration.ref);
    const identityArn = sesArn('identity', Fn.conditionIf(createDomain.logicalId, domain.valueAsString, sender.valueAsString).toString());

    // Existing manually verified email identities are referenced, never recreated or reverified.
    const identity = new ses.CfnEmailIdentity(this, 'DedicatedDomain', {
      emailIdentity: domain.valueAsString,
      configurationSetAttributes: { configurationSetName: configuration.ref },
      dkimAttributes: { signingEnabled: true }, dkimSigningAttributes: { nextSigningKeyLength: 'RSA_2048_BIT' },
      feedbackAttributes: { emailForwardingEnabled: false },
      mailFromAttributes: { mailFromDomain: Fn.join('', ['bounce.', domain.valueAsString]), behaviorOnMxFailure: 'REJECT_MESSAGE' },
    });
    identity.cfnOptions.condition = createDomain;
    identity.applyRemovalPolicy(RemovalPolicy.RETAIN);

    const topicName = 'marathon-photo-dev-ses-feedback';
    const feedbackKey = new kms.Key(this, 'FeedbackKey', { enableKeyRotation: true, removalPolicy: RemovalPolicy.RETAIN });
    feedbackKey.addToResourcePolicy(new iam.PolicyStatement({ sid: 'SesFeedbackEncryption',
      principals: [new iam.ServicePrincipal('ses.amazonaws.com')], actions: ['kms:GenerateDataKey', 'kms:Decrypt'], resources: ['*'],
      conditions: { StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID, 'aws:SourceArn': configurationArn } },
    }));
    const feedback = new sns.Topic(this, 'Feedback', { topicName, masterKey: feedbackKey, enforceSSL: true });
    feedback.applyRemovalPolicy(RemovalPolicy.RETAIN);
    feedback.addToResourcePolicy(new iam.PolicyStatement({ sid: 'OnlyLoginConfigurationPublishes',
      principals: [new iam.ServicePrincipal('ses.amazonaws.com')], actions: ['sns:Publish'], resources: [feedback.topicArn],
      conditions: { StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID, 'aws:SourceArn': configurationArn } },
    }));
    const queue = new sqs.Queue(this, 'PrivateFeedback', { queueName: 'marathon-photo-dev-ses-feedback',
      encryption: sqs.QueueEncryption.SQS_MANAGED, enforceSSL: true,
      retentionPeriod: Duration.days(1), removalPolicy: RemovalPolicy.RETAIN,
    });
    queue.addToResourcePolicy(new iam.PolicyStatement({ principals: [new iam.ServicePrincipal('sns.amazonaws.com')],
      actions: ['sqs:SendMessage'], resources: [queue.queueArn],
      conditions: { ArnEquals: { 'aws:SourceArn': feedback.topicArn }, StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID } },
    }));
    queue.addToResourcePolicy(new iam.PolicyStatement({ sid: 'RestrictPrivateFeedbackReads', effect: iam.Effect.DENY,
      principals: [new iam.AnyPrincipal()], actions: ['sqs:ReceiveMessage', 'sqs:DeleteMessage', 'sqs:ChangeMessageVisibility', 'sqs:PurgeQueue'],
      resources: [queue.queueArn], conditions: { ArnNotEquals: { 'aws:PrincipalArn': operator.valueAsString } },
    }));
    queue.addToResourcePolicy(new iam.PolicyStatement({ sid: 'SameAccountFeedbackOperatorOnly', effect: iam.Effect.DENY,
      principals: [new iam.AnyPrincipal()], actions: ['sqs:ReceiveMessage', 'sqs:DeleteMessage', 'sqs:ChangeMessageVisibility', 'sqs:PurgeQueue'],
      resources: [queue.queueArn], conditions: { StringNotEquals: { 'aws:PrincipalAccount': Aws.ACCOUNT_ID } },
    }));
    // A subscriber cannot add email, HTTP, cross-account or alternate-queue destinations,
    // even when a separate identity policy grants sns:Subscribe.
    for (const [sid, key, value] of [
      ['QueueProtocolOnly', 'sns:Protocol', 'sqs'], ['ExactPrivateQueueOnly', 'sns:Endpoint', queue.queueArn],
    ]) feedback.addToResourcePolicy(new iam.PolicyStatement({ sid, effect: iam.Effect.DENY,
      principals: [new iam.AnyPrincipal()], actions: ['sns:Subscribe'], resources: [feedback.topicArn],
      conditions: { StringNotEquals: { [key!]: value! } },
    }));
    const subscription = new sns.CfnSubscription(this, 'PrivateFeedbackSubscription', {
      topicArn: feedback.topicArn, protocol: 'sqs', endpoint: queue.queueArn, rawMessageDelivery: true,
    });
    subscription.addResourceDependency(queue.node.findChild('Policy').node.defaultChild as sqs.CfnQueuePolicy);
    const destination = new ses.CfnConfigurationSetEventDestination(this, 'BounceComplaintDestination', {
      configurationSetName: configuration.ref, eventDestination: { name: 'private-bounce-complaint', enabled: true,
        matchingEventTypes: ['bounce', 'complaint'], snsDestination: { topicArn: feedback.topicArn } },
    });
    destination.addResourceDependency(feedback.node.findChild('Policy').node.defaultChild as sns.CfnTopicPolicy);
    destination.addResourceDependency(feedbackKey.node.defaultChild as kms.CfnKey);
    destination.applyRemovalPolicy(RemovalPolicy.RETAIN);
    (feedback.node.findChild('Policy') as sns.TopicPolicy).applyRemovalPolicy(RemovalPolicy.RETAIN);
    (queue.node.findChild('Policy') as sqs.QueuePolicy).applyRemovalPolicy(RemovalPolicy.RETAIN);
    subscription.applyRemovalPolicy(RemovalPolicy.RETAIN);

    // Alarm notifications contain aggregate metrics only; feedback never reaches email.
    // Existing Monitoring owns this topic and its confirmed destination. No subscription is created.
    const alerts = sns.Topic.fromTopicArn(this, 'ExistingOperationsAlerts', this.formatArn({
      service: 'sns', resource: 'MarathonPhotoDev-Alerts-v1', arnFormat: ArnFormat.NO_RESOURCE_NAME,
    }));
    const alarm = (name: string, metric: cloudwatch.IMetric, threshold: number) => {
      const item = new cloudwatch.Alarm(this, name, { alarmName: `marathon-photo-dev-ses-${name}`,
        metric, threshold, evaluationPeriods: 1, comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING });
      item.addAlarmAction(new actions.SnsAction(alerts));
    };
    for (const [name, threshold] of [['BounceRate', 0.05], ['ComplaintRate', 0.001]] as const) {
      alarm(name, new cloudwatch.Metric({ namespace: 'AWS/SES', metricName: `Reputation.${name}`,
        dimensionsMap: { 'ses:configuration-set': configuration.ref }, statistic: 'Maximum', period: Duration.minutes(5) }), threshold);
    }
    alarm('FeedbackDeliveryFailures', feedback.metricNumberOfNotificationsFailed({ statistic: 'Sum', period: Duration.minutes(5) }), 1);
    alarm('FeedbackAwaitingReview', queue.metricApproximateNumberOfMessagesVisible({ statistic: 'Maximum', period: Duration.minutes(5) }), 1);

    const settingsKey = new kms.Key(this, 'SettingsKey', { enableKeyRotation: true, removalPolicy: RemovalPolicy.RETAIN });
    const settings = new secretsmanager.CfnSecret(this, 'RuntimeSettings', {
      name: 'marathon-photo/dev/ses-settings', kmsKeyId: settingsKey.keyArn,
      secretString: this.toJsonString({ [sesEnvironmentKeys[0]]: sender.valueAsString, [sesEnvironmentKeys[1]]: configuration.ref }),
    });
    settings.applyRemovalPolicy(RemovalPolicy.RETAIN);
    const sending = new iam.ManagedPolicy(this, 'ApiSendingPolicy', {
      managedPolicyName: 'SesLoginSending', path: '/marathon-photo/dev/', statements: [
        new iam.PolicyStatement({ sid: 'OnlyLoginSender', actions: ['ses:SendEmail'], resources: [identityArn, configurationArn],
          conditions: { StringEquals: { 'ses:FromAddress': sender.valueAsString, 'aws:RequestedRegion': 'us-east-1' } } }),
        new iam.PolicyStatement({ sid: 'DenyOtherSendingResources', effect: iam.Effect.DENY,
          actions: ['ses:SendEmail'], notResources: [identityArn, configurationArn] }),
        new iam.PolicyStatement({ sid: 'DenyOtherSenders', effect: iam.Effect.DENY, actions: ['ses:SendEmail'], resources: ['*'],
          conditions: { StringNotEquals: { 'ses:FromAddress': sender.valueAsString } } }),
        new iam.PolicyStatement({ sid: 'DenyRawBulkAndTemplatedApis', effect: iam.Effect.DENY,
          actions: ['ses:SendRawEmail', 'ses:SendTemplatedEmail', 'ses:SendBulkTemplatedEmail', 'ses:SendBulkEmail', 'ses:SendCustomVerificationEmail'], resources: ['*'] }),
      ],
    });
    const settingsRead = new iam.ManagedPolicy(this, 'ExecutionSettingsReadPolicy', {
      managedPolicyName: 'SesLoginSettingsRead', path: '/marathon-photo/dev/', statements: [
        new iam.PolicyStatement({ actions: ['secretsmanager:GetSecretValue'], resources: [settings.ref] }),
        new iam.PolicyStatement({ actions: ['kms:Decrypt'], resources: [settingsKey.keyArn], conditions: {
          StringEquals: { 'kms:ViaService': 'secretsmanager.us-east-1.amazonaws.com', 'kms:EncryptionContext:SecretARN': settings.ref },
        } }),
      ],
    });
    // Unattached policies: P6-001 must reconcile runtime drift and both permission boundaries first.
    for (const [name, value] of Object.entries({ DeploymentApprovalReference: approval.valueAsString, ConfigurationSet: configuration.ref,
      RuntimeSettingsSecretArn: settings.ref, ApiSendingPolicyArn: sending.managedPolicyArn,
      ExecutionSettingsReadPolicyArn: settingsRead.managedPolicyArn, FeedbackQueueUrl: queue.queueUrl,
    })) new CfnOutput(this, name, { value });
    const dns = (name: string, value: string) => {
      const output = new CfnOutput(this, name, { value }); output.condition = createDomain;
    };
    for (const [index, name, value] of [[1, identity.attrDkimDnsTokenName1, identity.attrDkimDnsTokenValue1],
      [2, identity.attrDkimDnsTokenName2, identity.attrDkimDnsTokenValue2], [3, identity.attrDkimDnsTokenName3, identity.attrDkimDnsTokenValue3]] as const) {
      dns(`DkimCname${index}`, Fn.join(' ', [name, 'CNAME', value]));
    }
    dns('MailFromMx', Fn.join('', ['bounce.', domain.valueAsString, ' MX 10 feedback-smtp.us-east-1.amazonses.com']));
    dns('MailFromSpf', Fn.join('', ['bounce.', domain.valueAsString, ' TXT "v=spf1 include:amazonses.com ~all"']));
  }
}
