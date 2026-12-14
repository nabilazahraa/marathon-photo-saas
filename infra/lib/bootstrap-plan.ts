import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { parse } from 'yaml';

// Offline design artifacts, not a deployed stack. Keep the canonical bootstrap contract.
type Document = Record<string, any>;
const sub = (value: string): Document => ({ 'Fn::Sub': value });
const arn = (service: string, resource: string, region = '${AWS::Region}'): Document =>
  sub(`arn:\${AWS::Partition}:${service}:${region}:\${AWS::AccountId}:${resource}`);
const policyArn = (name: string): Document => arn('iam', `policy/marathon-photo/dev/${name}`, '');
const runtimeRoles = ['Worker', 'DemoApi', 'Upload'].map(name =>
  arn('iam', `role/marathon-photo/dev/MarathonPhotoDev-${name}`, ''));
// CloudFormation may check a named role before its configured IAM path has been resolved.
// Limit root-path fallback to GetRole and DeleteRole for these exact project role names.
const rootPathRuntimeRoles = ['Worker', 'DemoApi', 'Upload'].map(name =>
  arn('iam', `role/MarathonPhotoDev-${name}`, ''));
const executionRoleArn = arn('iam', 'role/cdk-hnb659fds-cfn-exec-role-${AWS::AccountId}-${AWS::Region}', '');
const assetsArn = sub('arn:${AWS::Partition}:s3:::cdk-hnb659fds-assets-${AWS::AccountId}-${AWS::Region}');
const assetObjects = sub('arn:${AWS::Partition}:s3:::cdk-hnb659fds-assets-${AWS::AccountId}-${AWS::Region}/*');
const allow = (Sid: string, Action: string[], Resource: unknown, Condition?: Document): Document =>
  ({ Sid, Effect: 'Allow', Action, Resource, ...(Condition ? { Condition } : {}) });
const deny = (Sid: string, Action: string[], Resource: unknown, Condition?: Document): Document =>
  ({ ...allow(Sid, Action, Resource, Condition), Effect: 'Deny' });
const document = (Statement: Document[]): Document => ({ Version: '2012-10-17', Statement });
const region = { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } };
// Bucket ARNs carry no account ID; pin S3 grants to this account's buckets (P3-002 N2).
const ownBuckets = { StringEquals: { 'aws:RequestedRegion': 'us-east-1', 's3:ResourceAccount': sub('${AWS::AccountId}') } };
const workerFunctions = ['worker', 'upload-cleanup'].map(name => arn('lambda', `function:marathon-photo-dev-${name}`));
const cleanupRule = arn('events', 'rule/marathon-photo-dev-upload-cleanup');
// Foundation-owned external-access monitoring (P3-002 N1). The execution role cannot edit it.
const securityTopicName = 'MarathonPhotoDev-SecurityAlerts';
const securityRuleName = 'marathon-photo-dev-external-access';

export function securityPolicies(options: { hostedRuntime?: boolean } = {}): Record<string, Document> {
  const networkResource = arn('ec2', '*');
  const execution = document([
    allow('NetworkRead', ['ec2:DescribeVpcs', 'ec2:DescribeVpcAttribute', 'ec2:DescribeSubnets',
      'ec2:DescribeRouteTables', 'ec2:DescribeInternetGateways', 'ec2:DescribeNatGateways',
      'ec2:DescribeAddresses', 'ec2:DescribeSecurityGroups', 'ec2:DescribeSecurityGroupRules',
      'ec2:DescribeVpcEndpoints', 'ec2:DescribeAvailabilityZones', 'ec2:DescribeNetworkInterfaces'], '*', region),
    allow('NetworkCreate', ['ec2:CreateVpc', 'ec2:CreateSubnet', 'ec2:CreateRouteTable',
      'ec2:CreateInternetGateway', 'ec2:AllocateAddress', 'ec2:CreateNatGateway',
      'ec2:CreateSecurityGroup', 'ec2:CreateVpcEndpoint'], networkResource, region),
    allow('NetworkTagOnCreate', ['ec2:CreateTags'], networkResource, {
      StringEquals: { 'aws:RequestedRegion': 'us-east-1', 'aws:RequestTag/project': 'marathon-photo',
        'aws:RequestTag/env': 'dev', 'ec2:CreateAction': ['CreateVpc', 'CreateSubnet', 'CreateRouteTable',
          'CreateInternetGateway', 'AllocateAddress', 'CreateNatGateway', 'CreateSecurityGroup', 'CreateVpcEndpoint'] },
    }),
    allow('OwnedNetworkUpdateAndRollback', ['ec2:ModifyVpcAttribute', 'ec2:ModifySubnetAttribute',
      'ec2:AttachInternetGateway', 'ec2:DetachInternetGateway', 'ec2:AssociateRouteTable',
      'ec2:DisassociateRouteTable', 'ec2:CreateRoute', 'ec2:ReplaceRoute', 'ec2:DeleteRoute',
      'ec2:AuthorizeSecurityGroupIngress', 'ec2:AuthorizeSecurityGroupEgress',
      'ec2:RevokeSecurityGroupIngress', 'ec2:RevokeSecurityGroupEgress', 'ec2:ModifyVpcEndpoint',
      'ec2:DeleteVpc', 'ec2:DeleteSubnet', 'ec2:DeleteRouteTable', 'ec2:DeleteInternetGateway',
      'ec2:ReleaseAddress', 'ec2:DeleteNatGateway', 'ec2:DeleteSecurityGroup', 'ec2:DeleteVpcEndpoints'],
    networkResource, { StringEquals: { 'aws:RequestedRegion': 'us-east-1', 'aws:ResourceTag/project': 'marathon-photo', 'aws:ResourceTag/env': 'dev' } }),
    allow('Buckets', ['s3:CreateBucket', 's3:DeleteBucket', 's3:GetBucketPolicy', 's3:PutBucketPolicy',
      's3:DeleteBucketPolicy', 's3:GetBucketPublicAccessBlock', 's3:PutBucketPublicAccessBlock',
      's3:GetEncryptionConfiguration', 's3:PutEncryptionConfiguration', 's3:GetBucketOwnershipControls',
      's3:PutBucketOwnershipControls', 's3:GetLifecycleConfiguration', 's3:PutLifecycleConfiguration',
      's3:GetBucketTagging', 's3:PutBucketTagging', 's3:GetBucketLocation', 's3:GetBucketAcl',
      's3:GetBucketVersioning', 's3:ListBucket', 's3:GetBucketCORS', 's3:PutBucketCORS'],
    [sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*'), sub('arn:${AWS::Partition}:s3:::marathonphotodev-previews*')]),
    allow('Queues', ['sqs:CreateQueue', 'sqs:DeleteQueue', 'sqs:GetQueueAttributes', 'sqs:GetQueueUrl',
      'sqs:SetQueueAttributes', 'sqs:TagQueue', 'sqs:UntagQueue', 'sqs:ListQueueTags'],
    [arn('sqs', 'marathon-photo-dev-processing'), arn('sqs', 'MarathonPhotoDev-ProcessingDeadLetter*')]),
    allow('WorkerInfrastructure', ['lambda:CreateFunction', 'lambda:DeleteFunction', 'lambda:GetFunction',
      'lambda:GetFunctionConfiguration', 'lambda:UpdateFunctionCode', 'lambda:UpdateFunctionConfiguration',
      'lambda:PutFunctionConcurrency', 'lambda:DeleteFunctionConcurrency', 'lambda:GetFunctionConcurrency',
      'lambda:TagResource', 'lambda:UntagResource', 'lambda:ListTags'], workerFunctions),
    // The disabled cleanup schedule invokes its function through a resource policy (P3-010).
    // Only EventBridge may be granted invoke, and the rule may target only the cleanup
    // function, so a change set cannot open the function or forward events elsewhere.
    allow('CleanupInvokePermission', ['lambda:AddPermission'], workerFunctions[1],
      { StringEquals: { 'lambda:Principal': 'events.amazonaws.com' } }),
    allow('CleanupInvokePolicyLifecycle', ['lambda:RemovePermission', 'lambda:GetPolicy'], workerFunctions[1]),
    allow('CleanupScheduleTarget', ['events:PutTargets'], cleanupRule,
      // Multivalued key: every target in the request must be the cleanup function.
      { 'ForAllValues:ArnEquals': { 'events:TargetArn': workerFunctions[1] }, Null: { 'events:TargetArn': 'false' } }),
    allow('CleanupSchedule', ['events:PutRule', 'events:DeleteRule', 'events:DescribeRule',
      'events:RemoveTargets', 'events:ListTargetsByRule',
      'events:TagResource', 'events:UntagResource', 'events:ListTagsForResource'], cleanupRule),
    // Create has no resource-level authorization; all four actions support FunctionArn.
    // See https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html
    allow('CreateWorkerMapping', ['lambda:CreateEventSourceMapping'], '*', {
      ...region, ArnEquals: { 'lambda:FunctionArn': arn('lambda', 'function:marathon-photo-dev-worker') },
    }),
    // UUIDs are service-generated. Require the exact worker as well as account/region scope.
    allow('WorkerMappingLifecycle', ['lambda:GetEventSourceMapping',
      'lambda:UpdateEventSourceMapping', 'lambda:DeleteEventSourceMapping'], arn('lambda', 'event-source-mapping:*'), {
      ...region, ArnEquals: { 'lambda:FunctionArn': arn('lambda', 'function:marathon-photo-dev-worker') },
    }),
    // Mapping tag lifecycle APIs support resource ARNs, but not lambda:FunctionArn.
    // See https://docs.aws.amazon.com/service-authorization/latest/reference/list_lambda.html
    allow('WorkerMappingTagging', ['lambda:TagResource', 'lambda:UntagResource', 'lambda:ListTags'],
      arn('lambda', 'event-source-mapping:*'), region),
    allow('DatabaseInfrastructure', ['rds:CreateDBInstance', 'rds:DeleteDBInstance', 'rds:ModifyDBInstance',
      'rds:CreateDBSubnetGroup', 'rds:DeleteDBSubnetGroup', 'rds:ModifyDBSubnetGroup',
      'rds:CreateDBParameterGroup', 'rds:DeleteDBParameterGroup', 'rds:ModifyDBParameterGroup',
      'rds:ResetDBParameterGroup', 'rds:CreateDBSnapshot', 'rds:AddTagsToResource', 'rds:RemoveTagsFromResource',
      'rds:ListTagsForResource'], ['db', 'subgrp', 'pg', 'snapshot'].map(type => arn('rds', `${type}:marathonphotodev-*`))),
    allow('DatabaseRead', ['rds:DescribeDBInstances', 'rds:DescribeDBSubnetGroups', 'rds:DescribeDBParameterGroups',
      'rds:DescribeDBParameters', 'rds:DescribeEngineDefaultParameters', 'rds:DescribeDBSnapshots', 'rds:DescribeDBEngineVersions',
      'rds:DescribeOrderableDBInstanceOptions'], '*', region),
    allow('SecretInfrastructure', ['secretsmanager:CreateSecret', 'secretsmanager:DescribeSecret',
      'secretsmanager:GetSecretValue', 'secretsmanager:PutSecretValue', 'secretsmanager:UpdateSecret',
      'secretsmanager:DeleteSecret', 'secretsmanager:TagResource', 'secretsmanager:UntagResource',
      'secretsmanager:GetResourcePolicy'], ['bootstrap', 'app', 'identity', 'worker', 'public'].map(component =>
        arn('secretsmanager', `secret:marathon-photo/dev/${component}-??????`))),
    allow('GenerateDatabasePasswords', ['secretsmanager:GetRandomPassword'], '*', region),
    allow('WorkerLogs', ['logs:CreateLogGroup', 'logs:DeleteLogGroup', 'logs:PutRetentionPolicy',
      'logs:DeleteRetentionPolicy', 'logs:TagResource', 'logs:UntagResource', 'logs:ListTagsForResource'],
    arn('logs', 'log-group:MarathonPhotoDev-WorkerLogs*')),
    allow('LogRead', ['logs:DescribeLogGroups'], '*', region),
    allow('Monitoring', ['cloudwatch:PutMetricAlarm', 'cloudwatch:DeleteAlarms', 'cloudwatch:DescribeAlarms',
      'cloudwatch:TagResource', 'cloudwatch:UntagResource', 'cloudwatch:ListTagsForResource'], arn('cloudwatch', 'alarm:marathon-photo-dev-*')),
    allow('Dashboard', ['cloudwatch:PutDashboard', 'cloudwatch:GetDashboard', 'cloudwatch:DeleteDashboards'],
      arn('cloudwatch', 'dashboard/MarathonPhotoDev', '')),
    // Dashboards use global ARNs; authorize tag APIs through the approved regional endpoint.
    allow('DashboardTagging', ['cloudwatch:TagResource', 'cloudwatch:UntagResource', 'cloudwatch:ListTagsForResource'],
      arn('cloudwatch', 'dashboard/MarathonPhotoDev', ''), region),
    allow('AlertTopic', ['sns:CreateTopic', 'sns:DeleteTopic', 'sns:GetTopicAttributes', 'sns:SetTopicAttributes',
      'sns:TagResource', 'sns:UntagResource', 'sns:ListTagsForResource', 'sns:Subscribe', 'sns:ListSubscriptionsByTopic'],
    arn('sns', 'MarathonPhotoDev-Alerts*')),
    allow('AlertSubscriptionLifecycle', ['sns:GetSubscriptionAttributes', 'sns:SetSubscriptionAttributes',
      'sns:Unsubscribe'], arn('sns', 'MarathonPhotoDev-Alerts*')),
    allow('CreateBoundedRuntimeRoles', ['iam:CreateRole', 'iam:PutRolePermissionsBoundary'], runtimeRoles,
      { ArnEquals: { 'iam:PermissionsBoundary': policyArn('RuntimeBoundary') } }),
    allow('ManageRuntimeInlinePermissions', ['iam:GetRole', 'iam:DeleteRole', 'iam:UpdateAssumeRolePolicy',
      'iam:UpdateRole', 'iam:TagRole', 'iam:UntagRole', 'iam:ListRoleTags', 'iam:PutRolePolicy',
      'iam:GetRolePolicy', 'iam:DeleteRolePolicy', 'iam:ListRolePolicies', 'iam:ListAttachedRolePolicies'], runtimeRoles),
    // CFN role lifecycle handlers may authorize GetRole/DeleteRole against the
    // root-path name while probing or rolling back a not-yet-visible IAM role.
    // Do not allow creation, policy edits or boundary changes on these fallback ARNs.
    allow('ExactNamedRoleLookupAndRollback', ['iam:GetRole', 'iam:DeleteRole'], rootPathRuntimeRoles),
    allow('PassWorkerToLambda', ['iam:PassRole'], [runtimeRoles[0]],
      { StringEquals: { 'iam:PassedToService': 'lambda.amazonaws.com' } }),
    allow('ReadPackagedAssets', ['s3:GetObject', 's3:GetObjectVersion'], assetObjects),
    allow('BootstrapVersionRead', ['ssm:GetParameters'],
      arn('ssm', 'parameter/cdk-bootstrap/hnb659fds/version')),
    // RDS requires this service-linked role on accounts that do not already have it.
    // Its existence must be established by the security operator before deployment.
    deny('NeverRemoveBoundary', ['iam:DeleteRolePermissionsBoundary'], '*'),
    deny('NeverEditSecurityFoundation', ['iam:CreatePolicy', 'iam:CreatePolicyVersion', 'iam:DeletePolicy',
      'iam:DeletePolicyVersion', 'iam:SetDefaultPolicyVersion', 'iam:AttachRolePolicy',
      'iam:DetachRolePolicy', 'iam:CreateUser', 'iam:CreateAccessKey', 'iam:CreateServiceLinkedRole'], '*'),
    deny('NeverEditSecurityMonitoring', ['access-analyzer:*'], '*'),
    deny('NeverEditSecurityAlerts', ['sns:*', 'events:*'], [arn('sns', securityTopicName), arn('events', `rule/${securityRuleName}`)]),
  ]);
  const applicationStacks = [
    'MarathonPhotoDevNetwork', 'MarathonPhotoDevDatabase', 'MarathonPhotoDevStorage',
    'MarathonPhotoDevMessaging', 'MarathonPhotoDevApplication', 'MarathonPhotoDevProcessing',
    'MarathonPhotoDevMonitoring',
  ].map(name => arn('cloudformation', `stack/${name}/*`, 'us-east-1'));
  const deploy = document([
    // Temporary historical custody reads; remove after separately verified legacy disposition.
    allow('LegacyApplicationInspection', ['cloudformation:DescribeStacks', 'cloudformation:DescribeStackEvents',
      'cloudformation:DescribeStackResources', 'cloudformation:GetTemplate'],
    arn('cloudformation', 'stack/MarathonPhotoDev/*', 'us-east-1'), region),
    // Only these APIs support RoleArn. Require the explicit restricted role on every request.
    allow('ApplicationStackRoleOperations', ['cloudformation:CreateChangeSet', 'cloudformation:CreateStack',
      'cloudformation:UpdateStack', 'cloudformation:RollbackStack', 'cloudformation:ContinueUpdateRollback'],
    applicationStacks, { ...region, ArnEquals: { 'cloudformation:RoleArn': executionRoleArn } }),
    // Change-set describe/execute/delete authorize the owning stack, not a changeset ARN.
    // ExecuteChangeSet does not support RoleArn; verify its associated role before execution.
    allow('ApplicationStackOperations', ['cloudformation:DescribeChangeSet', 'cloudformation:ExecuteChangeSet',
      'cloudformation:DeleteChangeSet', 'cloudformation:DescribeStacks', 'cloudformation:DescribeStackEvents',
      'cloudformation:DescribeStackResources', 'cloudformation:GetTemplate', 'cloudformation:GetTemplateSummary'],
    applicationStacks, region),
    // Stack tag dependencies only; CreateAction is service-supplied, not a standalone-tag escape.
    allow('ApplicationStackTagging', ['cloudformation:TagResource'], applicationStacks, {
      StringEquals: { 'aws:RequestedRegion': 'us-east-1',
        'cloudformation:CreateAction': ['CreateChangeSet', 'ExecuteChangeSet', 'CreateStack', 'UpdateStack'] },
    }),
    // CreateStack has no documented UntagResource dependency. Keep that parent excluded.
    allow('ApplicationStackUntagging', ['cloudformation:UntagResource'], applicationStacks, {
      StringEquals: { 'aws:RequestedRegion': 'us-east-1',
        'cloudformation:CreateAction': ['CreateChangeSet', 'ExecuteChangeSet', 'UpdateStack'] },
    }),
    // ValidateTemplate has no resource-level scope. Inline GetTemplateSummary is intentionally not granted.
    allow('TemplateValidation', ['cloudformation:ValidateTemplate'], '*', region),
    allow('OnlyExecutionRole', ['iam:PassRole'], executionRoleArn,
      { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } }),
    allow('Version', ['ssm:GetParameter', 'ssm:GetParameters'], arn('ssm', 'parameter/cdk-bootstrap/hnb659fds/version')),
    allow('ReadAssetsBucket', ['s3:GetBucketLocation', 's3:ListBucket'], assetsArn),
    allow('ReadAssets', ['s3:GetObject', 's3:GetObjectVersion'], assetObjects),
  ]);
  const file = document([
    allow('OnlyAssetsBucket', ['s3:GetBucketLocation', 's3:ListBucket', 's3:ListBucketMultipartUploads'], assetsArn),
    allow('OnlyAssetObjects', ['s3:GetObject', 's3:GetObjectVersion', 's3:PutObject',
      's3:AbortMultipartUpload', 's3:ListMultipartUploadParts'], assetObjects),
  ]);
  // Ceiling only: inline role policies still narrow grants to actual resources.
  const runtime = document([
    allow('OriginalReads', ['s3:GetObject'], sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*/originals/*'), ownBuckets),
    allow('OriginalConditionalDeletes', ['s3:DeleteObject'],
      sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*/originals/*'),
      { ...ownBuckets, Null: { 's3:if-match': 'false' }, StringNotEquals: { 's3:if-match': '*' } }),
    allow('OriginalUploads', ['s3:PutObject', 's3:AbortMultipartUpload', 's3:ListMultipartUploadParts'],
      sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*/originals/*'), ownBuckets),
    allow('VariantWrites', ['s3:PutObject'], ['previews', 'thumbnails'].map(prefix =>
      sub(`arn:\${AWS::Partition}:s3:::marathonphotodev-previews*/${prefix}/*`)), ownBuckets),
    // P3-021: purge derivatives of deleted photos (same prefixes and bucket condition).
    allow('VariantDeletes', ['s3:DeleteObject'], ['previews', 'thumbnails'].map(prefix =>
      sub(`arn:\${AWS::Partition}:s3:::marathonphotodev-previews*/${prefix}/*`)), ownBuckets),
    ...(options.hostedRuntime ? [
    allow('VariantReads', ['s3:GetObject'], ['previews', 'thumbnails'].map(prefix =>
      sub(`arn:\${AWS::Partition}:s3:::marathonphotodev-previews*/${prefix}/*`)), ownBuckets),
    allow('HostedLocatorKey', ['secretsmanager:GetSecretValue'],
      arn('secretsmanager', 'secret:marathon-photo/dev/locator-*')),
    // P4-007 branding: API logo/cover objects in the originals bucket (hosted API only). The
    // ceiling is s3:*Object on branding/* only (read, write and delete of replaced files): the
    // shortest form, as this policy is near IAM's 6,144-character limit. The API role's own
    // policy names its three actions exactly (application-stack.ts).
    allow('BrandingObjects', ['s3:*Object'],
      sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*/branding/*'), ownBuckets),
    allow('OriginalMetadata', ['s3:ListBucket'], sub('arn:${AWS::Partition}:s3:::marathonphotodev-originals*'),
      { StringEquals: ownBuckets.StringEquals, StringLike: { 's3:prefix': 'originals/*' }, NumericLessThanEquals: { 's3:max-keys': '1' } }),
    ] : []),
    allow('ProcessingQueue', ['sqs:SendMessage', 'sqs:ReceiveMessage', 'sqs:DeleteMessage', 'sqs:ChangeMessageVisibility',
      'sqs:GetQueueAttributes', 'sqs:GetQueueUrl'], arn('sqs', 'marathon-photo-dev-processing')),
    allow('RuntimeSecretsOnly', ['secretsmanager:GetSecretValue'], ['app', 'identity', 'worker', 'public'].map(component =>
      arn('secretsmanager', `secret:marathon-photo/dev/${component}-??????`))),
    allow('WorkerLogWrites', ['logs:CreateLogStream', 'logs:PutLogEvents'], arn('logs', 'log-group:MarathonPhotoDev-WorkerLogs*:*')),
    allow('RuntimeENIs', ['ec2:CreateNetworkInterface', 'ec2:DescribeNetworkInterfaces',
      'ec2:DescribeSubnets', 'ec2:DeleteNetworkInterface', 'ec2:AssignPrivateIpAddresses',
      'ec2:UnassignPrivateIpAddresses', 'rekognition:DetectText'], '*', region),
    // P4-008: ceiling for worker and API face calls; per-event marathon-* collections only.
    allow('FaceCollections', ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:SearchFaces',
      'rekognition:DeleteFaces', 'rekognition:DeleteCollection'], sub('arn:${AWS::Partition}:rekognition:us-east-1:${AWS::AccountId}:collection/marathon-*')),
    // P4-012: ceiling for the worker's person detection (bib on a runner); us-east-1 only.
    allow('PersonLabels', ['rekognition:DetectLabels'], '*', region),
    allow('OnlyUploadAssumption', ['sts:AssumeRole'], [runtimeRoles[2]]),
    deny('NoIdentityAdministration', ['iam:*', 'organizations:*', 'account:*'], '*'),
  ]);
  // IAM managed policies are limited to 6,144 non-whitespace characters after substitution.
  // Split resource-scoped execution grants; the boundary is a ceiling, not an extra grant.
  const executionParts: Record<string, Document> = {};
  let statements: Document[] = [];
  for (const statement of execution.Statement) {
    if (JSON.stringify(document([...statements, statement])).length > 4800) {
      executionParts[`ExecutionPermissions${Object.keys(executionParts).length + 1}`] = document(statements);
      statements = [];
    }
    statements.push(statement);
  }
  executionParts[`ExecutionPermissions${Object.keys(executionParts).length + 1}`] = document(statements);
  // R1: observed early recovery probes use these two root names, never Upload.
  const rootRecoveryReads = allow('RootRecoveryPolicyReads',
    ['iam:ListRolePolicies', 'iam:ListAttachedRolePolicies'], rootPathRuntimeRoles.slice(0, 2));
  // Preserve the reviewed three-policy partition and bootstrap attachments. The
  // resolved managed-policy quota tests still check this exact final addition.
  executionParts[`ExecutionPermissions${Object.keys(executionParts).length}`]!.Statement.push(rootRecoveryReads);
  // Explicit denies stay in ExecutionPermissions, where they apply; the ceiling omits those
  // actions, so repeating the denies here would only consume the 6,144-character quota.
  const identityStatements = execution.Statement.filter((s: Document) => s.Effect === 'Allow'
    && s.Action.every((a: string) => a.startsWith('iam:'))).concat(rootRecoveryReads);
  const serviceActions = [...new Set<string>(execution.Statement.filter((s: Document) => s.Effect === 'Allow')
    .flatMap((s: Document) => s.Action).filter((a: string) => !a.startsWith('iam:')))];
  const executionBoundary = document([
    allow('RegionalServiceCeiling', serviceActions, '*', region), ...identityStatements,
  ].map(({ Sid: _sid, ...authorization }: Document) => authorization)); // Optional IDs only; no scope compaction.
  return { ...executionParts, ExecutionBoundary: executionBoundary, DeploymentBoundary: deploy, FilePublishingBoundary: file,
    RuntimeBoundary: runtime, DisabledBoundary: document([deny('Disabled', ['*'], '*')]) };
}

/**
 * P3-002 N1: the execution role can still edit runtime-role trust and bucket/queue/topic
 * policies. An account analyzer reports any resulting external access; EventBridge forwards
 * active findings to a foundation-owned topic that the execution role is denied editing.
 * Detective, not preventive: deploy-time trust/resource-policy diff review still applies.
 */
function externalAccessMonitoring(): Document {
  const retain = { DeletionPolicy: 'Retain', UpdateReplacePolicy: 'Retain' };
  return {
    ExternalAccessAnalyzer: { Type: 'AWS::AccessAnalyzer::Analyzer', ...retain,
      Properties: { AnalyzerName: 'MarathonPhotoDev-ExternalAccess', Type: 'ACCOUNT' } },
    SecurityAlerts: { Type: 'AWS::SNS::Topic', ...retain, Properties: { TopicName: securityTopicName } },
    SecurityAlertSubscription: { Type: 'AWS::SNS::Subscription', ...retain, Properties: {
      TopicArn: { Ref: 'SecurityAlerts' }, Protocol: 'email', Endpoint: { Ref: 'SecurityAlertEmail' } } },
    SecurityAlertsPolicy: { Type: 'AWS::SNS::TopicPolicy', ...retain, Properties: {
      Topics: [{ Ref: 'SecurityAlerts' }],
      PolicyDocument: document([
        { Sid: 'ExternalAccessFindingsOnly', Effect: 'Allow', Principal: { Service: 'events.amazonaws.com' },
          Action: 'sns:Publish', Resource: { Ref: 'SecurityAlerts' },
          Condition: { ArnEquals: { 'aws:SourceArn': { 'Fn::GetAtt': ['ExternalAccessFindings', 'Arn'] } } } },
        { Sid: 'EnforceTLS', Effect: 'Deny', Principal: '*', Action: 'sns:Publish', Resource: { Ref: 'SecurityAlerts' },
          Condition: { Bool: { 'aws:SecureTransport': 'false' } } },
      ]),
    } },
    ExternalAccessFindings: { Type: 'AWS::Events::Rule', ...retain, Properties: {
      Name: securityRuleName, State: 'ENABLED',
      Description: 'Active IAM Access Analyzer external-access findings for the development account',
      EventPattern: { source: ['aws.access-analyzer'], 'detail-type': ['Access Analyzer Finding'],
        detail: { status: ['ACTIVE'] } },
      Targets: [{ Id: 'SecurityAlerts', Arn: { Ref: 'SecurityAlerts' } }],
    } },
  };
}

/** Reads a pinned local CLI template; performs no AWS calls or credential lookups. */
export function bootstrapPlan(): { foundation: Document; bootstrap: Document } {
  const cliRoot = dirname(require.resolve('aws-cdk/package.json'));
  const bootstrap = parse(readFileSync(join(cliRoot, 'lib/api/bootstrap/bootstrap-template.yaml'), 'utf8')) as Document;
  if (bootstrap.Outputs.BootstrapVersion.Value !== '34') throw new Error('Review new upstream bootstrap contract before rendering');
  const policies = securityPolicies();
  const foundation = {
    AWSTemplateFormatVersion: '2010-09-09',
    Description: 'P3-002 security-admin-owned policies. Local design, separate approval required.',
    Parameters: {
      ApprovedDevAccount: { Type: 'String', AllowedPattern: '[0-9]{12}' },
      SecurityAlertEmail: { Type: 'String', NoEcho: true, MinLength: 3, MaxLength: 254, AllowedPattern: '[^\\s@]+@[^\\s@]+\\.[^\\s@]+',
        Description: 'Owner-approved monitored address for external-access findings; supply privately, never in source.' },
    },
    Rules: { DevelopmentOnly: { Assertions: [{ Assert: { 'Fn::Equals': [
      { Ref: 'AWS::AccountId' }, { Ref: 'ApprovedDevAccount' },
    ] }, AssertDescription: 'Only the approved development account.' }, { Assert: { 'Fn::Equals': [
      { Ref: 'AWS::Region' }, 'us-east-1',
    ] }, AssertDescription: 'Only us-east-1.' }] } },
    Resources: {
      ...Object.fromEntries(Object.entries(policies).map(([name, PolicyDocument]) => [name, {
        Type: 'AWS::IAM::ManagedPolicy', DeletionPolicy: 'Retain', UpdateReplacePolicy: 'Retain',
        Properties: { ManagedPolicyName: name, Path: '/marathon-photo/dev/', PolicyDocument },
      }])),
      ...externalAccessMonitoring(),
    },
  };
  bootstrap.Description = 'P3-002 restricted CDK bootstrap plan; owner/security approval required before use';
  bootstrap.Parameters.BootstrapVariant.Default = 'MarathonPhoto P3-002 restricted v1';
  bootstrap.Parameters.Qualifier.AllowedValues = ['hnb659fds'];
  bootstrap.Parameters.FileAssetsBucketKmsKeyId.Default = 'AWS_MANAGED_KEY';
  bootstrap.Parameters.FileAssetsBucketKmsKeyId.AllowedValues = ['AWS_MANAGED_KEY'];
  bootstrap.Parameters.PublicAccessBlockConfiguration.AllowedValues = ['true'];
  bootstrap.Parameters.UseExamplePermissionsBoundary.AllowedValues = ['false'];
  bootstrap.Parameters.ApprovedDeploymentPrincipalArn = {
    Type: 'String', AllowedPattern: 'arn:aws:iam::[0-9]{12}:role/[a-zA-Z0-9+=,.@_/-]+',
    Description: 'Exact owner-approved same-account SSO/operator role ARN; no wildcard or account-wide trust.',
  };
  bootstrap.Parameters.ApprovedDevAccount = { Type: 'String', AllowedPattern: '[0-9]{12}' };
  bootstrap.Rules = { SameAccountOperator: { Assertions: [{ Assert: { 'Fn::Equals': [
    { Ref: 'ApprovedDevAccount' }, { Ref: 'AWS::AccountId' },
  ] }, AssertDescription: 'Deployment operator must belong to this development account.' }, {
    Assert: { 'Fn::Equals': [{ Ref: 'AWS::Region' }, 'us-east-1'] }, AssertDescription: 'Only us-east-1 is approved.',
  }] } };
  const operatorTrust = document([{
    Effect: 'Allow', Action: ['sts:AssumeRole', 'sts:TagSession'],
    Principal: { AWS: sub('arn:${AWS::Partition}:iam::${AWS::AccountId}:root') },
    Condition: { ArnEquals: { 'aws:PrincipalArn': { Ref: 'ApprovedDeploymentPrincipalArn' } },
      Null: { 'sts:ExternalId': 'true' } },
  }]);
  const rolePolicies: Record<string, string> = {
    DeploymentActionRole: 'DeploymentBoundary', FilePublishingRole: 'FilePublishingBoundary',
    CloudFormationExecutionRole: 'ExecutionBoundary', LookupRole: 'DisabledBoundary', ImagePublishingRole: 'DisabledBoundary',
  };
  for (const [id, policy] of Object.entries(rolePolicies)) {
    const role = bootstrap.Resources[id].Properties;
    role.ManagedPolicyArns = id === 'CloudFormationExecutionRole'
      ? Object.keys(policies).filter(name => name.startsWith('ExecutionPermissions')).map(policyArn) : [policyArn(policy)];
    role.PermissionsBoundary = policyArn(policy);
    delete role.Policies;
    if (id !== 'CloudFormationExecutionRole') {
      role.AssumeRolePolicyDocument = ['LookupRole', 'ImagePublishingRole'].includes(id)
        ? document([{ Effect: 'Deny', Action: ['sts:AssumeRole', 'sts:TagSession'], Principal: { AWS: '*' } }])
        : operatorTrust;
    }
  }
  // No image assets or customer KMS key in this app. Keep inactive roles for the contract.
  for (const id of ['ContainerAssetsRepository', 'FilePublishingRoleDefaultPolicy', 'ImagePublishingRoleDefaultPolicy', 'FileAssetsBucketEncryptionKey',
    'FileAssetsBucketEncryptionKeyAlias', 'CdkBoostrapPermissionsBoundaryPolicy']) delete bootstrap.Resources[id];
  delete bootstrap.Outputs.ImageRepositoryName;
  delete bootstrap.Outputs.FileAssetKeyArn;
  bootstrap.Outputs.BootstrapVariant = { Value: { Ref: 'BootstrapVariant' } };
  const bucket = bootstrap.Resources.StagingBucket.Properties;
  bucket.BucketName = sub('cdk-${Qualifier}-assets-${AWS::AccountId}-${AWS::Region}');
  bucket.PublicAccessBlockConfiguration = { BlockPublicAcls: true, BlockPublicPolicy: true,
    IgnorePublicAcls: true, RestrictPublicBuckets: true };
  bucket.BucketEncryption = { ServerSideEncryptionConfiguration: [{ ServerSideEncryptionByDefault: { SSEAlgorithm: 'AES256' } }] };
  bucket.OwnershipControls = { Rules: [{ ObjectOwnership: 'BucketOwnerEnforced' }] };
  delete bucket.AccessControl;
  const bucketPolicy = bootstrap.Resources.StagingBucketPolicy;
  bucketPolicy.DeletionPolicy = 'Retain';
  bucketPolicy.UpdateReplacePolicy = 'Retain';
  bucketPolicy.Properties.PolicyDocument.Statement.push({
    Sid: 'MinimumTLS12', Effect: 'Deny', Action: 's3:*', Principal: '*',
    Resource: [sub('${StagingBucket.Arn}'), sub('${StagingBucket.Arn}/*')],
    Condition: { NumericLessThan: { 's3:TlsVersion': 1.2 } },
  });
  // Parameterize only actual approved inputs. Removed defaults cannot re-enable broad trust,
  // AdministratorAccess, example allow-all boundaries, custom assets or KMS/ECR permissions.
  bootstrap.Parameters = Object.fromEntries(['Qualifier', 'BootstrapVariant', 'ApprovedDeploymentPrincipalArn', 'ApprovedDevAccount']
    .map(name => [name, bootstrap.Parameters[name]]));
  delete bootstrap.Conditions;
  return { foundation, bootstrap };
}
