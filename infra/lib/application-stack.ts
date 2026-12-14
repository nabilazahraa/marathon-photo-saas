import { ArnFormat, CfnCondition, CfnOutput, CfnParameter, CfnRule, Fn, Duration, StackProps, Token, aws_iam as iam, aws_s3 as s3, aws_secretsmanager as secretsmanager, aws_sqs as sqs } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, faceCollectionsArn, importValue } from './stack-contracts';
import { DOWNLOAD_ROLE_NAME, LOGIN_CONFIGURATION_SET, SANDBOX_RECIPIENT_PARAMETER, SENDER_ADDRESS_PARAMETER, STAFF_PROVISIONING_ACTIONS, STAFF_USER_POOL_ID, sesArn } from './p6-001-release';

/** Existing access scaffold only; no API compute and no Network imports. */
export interface ApplicationStackProps extends StackProps {
  readonly runtimeIntegration?: boolean;
  readonly frontendStage?: 'stage1' | 'stage2';
  /** P6-001 live configuration (p6-001-release.ts): login sender, sandbox recipient, live statement order. */
  readonly liveRelease?: boolean;
}
export class ApplicationStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevApplication', props: ApplicationStackProps = {}) {
    if (id !== 'MarathonPhotoDevApplication') throw new Error('Application stack name is fixed');
    if (props.liveRelease && (!props.runtimeIntegration || props.frontendStage !== 'stage1')) {
      throw new Error('The P6-001 live configuration is the stage1 runtime integration');
    }
    super(scope, id, props);
    // Supplied from the separately reviewed security foundation, never created by this stack.
    const runtimeBoundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'RuntimeBoundary',
      this.formatArn({ service: 'iam', region: '', resource: 'policy',
        resourceName: 'marathon-photo/dev/RuntimeBoundary', arnFormat: ArnFormat.SLASH_RESOURCE_NAME }));
    const originals = s3.Bucket.fromBucketArn(this, 'OriginalsView', importValue('Storage', 'OriginalsBucketArn'));
    const queue = sqs.Queue.fromQueueArn(this, 'ProcessingView', importValue('Messaging', 'ProcessingQueueArn'));
    const loginSecrets = Object.fromEntries(['app', 'identity', 'public'].map(component => [component,
      secretsmanager.Secret.fromSecretCompleteArn(this, `${component}LoginView`,
        importValue('Database', `${component[0]!.toUpperCase()}${component.slice(1)}SecretArn`)),
    ])) as Record<'app' | 'identity' | 'public', secretsmanager.ISecret>;
    const demoApiRole = new iam.Role(this, 'DemoApiRole', {
      roleName: 'MarathonPhotoDev-DemoApi', path: '/marathon-photo/dev/', permissionsBoundary: runtimeBoundary,
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account },
          ArnLike: { 'aws:SourceArn': this.formatArn({ service: 'ecs', resource: '*', arnFormat: ArnFormat.NO_RESOURCE_NAME }) } },
      }),
      description: 'Future private demo API task role; no ECS service is created by P3-002.',
    });
    for (const component of ['app', 'identity', 'public'] as const) {
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        actions: ['secretsmanager:GetSecretValue'], resources: [loginSecrets[component].secretArn],
      }));
    }
    demoApiRole.addToPolicy(new iam.PolicyStatement({ actions: ['sqs:SendMessage'], resources: [queue.queueArn] }));
    if (props.runtimeIntegration) {
      if (props.frontendStage !== 'stage1') new CfnRule(this, 'RuntimeAmendmentLocalOnly', { assertions: [{
        assert: Fn.conditionEquals('LOCAL_ONLY', 'RELEASED'),
        assertDescription: 'Runtime policy update needs independent review and exact-head owner release',
      }] });
      const previews = s3.Bucket.fromBucketArn(this, 'PreviewsView', importValue('Storage', 'PreviewsBucketArn'));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'], resources: [previews.arnForObjects('previews/*'), previews.arnForObjects('thumbnails/*')],
      }));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.DENY, actions: ['s3:GetObject', 's3:GetObjectVersion'],
      resources: [originals.arnForObjects('originals/*')],
      }));
      // P4-007 branding: the API re-encodes and stores event logos and covers under
      // branding/<org>/<event>/ in the originals bucket and streams them back to staff.
      // Branding cleanup: it deletes a replaced or removed logo or cover file.
      demoApiRole.addToPolicy(new iam.PolicyStatement({
      sid: 'BrandingObjects', actions: ['s3:GetObject', 's3:PutObject', 's3:DeleteObject'],
      resources: [originals.arnForObjects('branding/*')],
      }));
    }
    // P4-008: selfie enrollment, search and withdrawal (P4-003 step 2); never collection lifecycle.
    const faceStatement = () => new iam.PolicyStatement({
      actions: ['rekognition:IndexFaces', 'rekognition:SearchFaces', 'rekognition:DeleteFaces'],
      resources: [faceCollectionsArn()],
    });
    if (props.runtimeIntegration && !props.liveRelease) demoApiRole.addToPolicy(faceStatement());
    const uploadRole = new iam.Role(this, 'UploadRole', {
      roleName: 'MarathonPhotoDev-Upload', path: '/marathon-photo/dev/', permissionsBoundary: runtimeBoundary,
      assumedBy: new iam.ArnPrincipal(demoApiRole.roleArn), maxSessionDuration: Duration.hours(1),
      description: 'Server-side multipart presigning only after live photographer assignment checks.',
    });
    uploadRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:PutObject', 's3:AbortMultipartUpload', 's3:ListMultipartUploadParts'],
      resources: [originals.arnForObjects('originals/*')],
    }));
    if (props.runtimeIntegration) {
      uploadRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:ListBucket'], resources: [originals.bucketArn],
      conditions: { StringLike: { 's3:prefix': 'originals/*' }, NumericLessThanEquals: { 's3:max-keys': '1' } },
      }));
      uploadRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.DENY, actions: ['s3:GetObject', 's3:GetObjectVersion'],
      resources: [originals.arnForObjects('originals/*')],
      }));
    }
    // P5-007 (live only): the API may also assume the SecurityFoundation download role, whose
    // own policy and the API's per-download session policy limit it to reading originals.
    const downloadRoleArn = this.formatArn({ service: 'iam', region: '', resource: 'role',
      resourceName: DOWNLOAD_ROLE_NAME, arnFormat: ArnFormat.SLASH_RESOURCE_NAME });
    demoApiRole.addToPolicy(new iam.PolicyStatement({ actions: ['sts:AssumeRole'],
      resources: [uploadRole.roleArn, ...(props.liveRelease ? [downloadRoleArn] : [])] }));
    if (props.liveRelease) {
      // P4-001/P4-006 email OTP: one verified sender through the login configuration set; in the
      // development SES sandbox also one verified recipient identity (empty means none).
      const sender = new CfnParameter(this, 'SenderAddress', SENDER_ADDRESS_PARAMETER);
      const recipient = new CfnParameter(this, 'SandboxRecipientAddress', SANDBOX_RECIPIENT_PARAMETER);
      const hasRecipient = new CfnCondition(this, 'HasSandboxRecipient', {
        expression: Fn.conditionNot(Fn.conditionEquals(recipient.valueAsString, '')),
      });
      const sending = [sesArn('identity', { Ref: sender.logicalId }), sesArn('configuration-set', LOGIN_CONFIGURATION_SET),
        { 'Fn::If': [hasRecipient.logicalId, sesArn('identity', { Ref: recipient.logicalId }), { Ref: 'AWS::NoValue' }] }]
        .map(value => Token.asString(value));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        sid: 'OnlyLoginSender', actions: ['ses:SendEmail'], resources: sending,
        conditions: { StringEquals: { 'aws:RequestedRegion': 'us-east-1', 'ses:FromAddress': sender.valueAsString } },
      }));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        sid: 'DenyOtherSendingResources', effect: iam.Effect.DENY, actions: ['ses:SendEmail'], notResources: sending,
      }));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        sid: 'DenyOtherSenders', effect: iam.Effect.DENY, actions: ['ses:SendEmail'], resources: ['*'],
        conditions: { StringNotEquals: { 'ses:FromAddress': sender.valueAsString } },
      }));
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        sid: 'DenyRawBulkAndTemplatedApis', effect: iam.Effect.DENY, resources: ['*'],
        actions: ['ses:SendRawEmail', 'ses:SendTemplatedEmail', 'ses:SendBulkTemplatedEmail', 'ses:SendBulkEmail', 'ses:SendCustomVerificationEmail'],
      }));
      demoApiRole.addToPolicy(faceStatement());
      // P6-009: look up and create invited staff in the one dashboard pool; nothing else.
      demoApiRole.addToPolicy(new iam.PolicyStatement({
        sid: 'StaffProvisioning', actions: STAFF_PROVISIONING_ACTIONS,
        resources: [this.formatArn({ service: 'cognito-idp', resource: 'userpool', resourceName: STAFF_USER_POOL_ID,
          arnFormat: ArnFormat.SLASH_RESOURCE_NAME })],
      }));
    }

    new CfnOutput(this, 'DemoApiRoleArn', { value: demoApiRole.roleArn });
    new CfnOutput(this, 'UploadRoleArn', { value: uploadRole.roleArn });
  }
}
