/** Offline, frontend-only permission proposal. Never replaces Stage1 IAM documents. */
export function gen3ProvisioningPolicies(account: string, operatorPrincipalArn?: string) {
  if (!/^[0-9]{12}$/.test(account)) throw new Error('Exact approved account required');
  const arn = (service: string, resource: string) => `arn:aws:${service}:us-east-1:${account}:${resource}`;
  const iam = (kind: string, name: string) => `arn:aws:iam::${account}:${kind}/marathon-photo/dev/${name}`;
  const app = arn('amplifygen3', 'app/marathon-photo-dev-web');
  const env = (name: string) => app + '/environment/' + name;
  const deployments = env('production') + '/deployment/*';
  const table = arn('dynamodb', 'table/marathon-photo-dev-web-auth');
  const keys = arn('kms', 'key/*');
  const logs = arn('logs', 'log-group:/aws/amplifygen3/marathon-photo-dev-web/production/*');
  const role = (name: string) => iam('role', 'MarathonPhotoDev-' + name);
  const boundary = (name: string) => iam('policy', name + 'Boundary');
  const execution = role('Gen3Execution');
  const region = { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } };
  const owned = { StringEquals: { 'aws:ResourceTag/project': 'marathon-photo', 'aws:ResourceTag/env': 'dev', 'aws:ResourceTag/component': 'web-session' } };
  const allow = (Sid: string, Action: string[], Resource: string | string[], Condition?: object) =>
    ({ Sid, Effect: 'Allow', Action, Resource, ...(Condition ? { Condition } : {}) });
  const doc = (Statement: object[]) => ({ Version: '2012-10-17', Statement });
  const runtimeBoundary = doc([
    allow('EphemeralRowsOnly', ['dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:DeleteItem'], table,
      { 'ForAllValues:StringLike': { 'dynamodb:LeadingKeys': ['session#*', 'pending#*'] }, Null: { 'dynamodb:LeadingKeys': 'false' } }),
    allow('EnvelopeOnly', ['kms:GenerateDataKey', 'kms:Decrypt'], keys, {
      StringEquals: { ...owned.StringEquals, 'kms:EncryptionContext:scope': 'marathon-photo-dev-web-auth' },
      'ForAllValues:StringEquals': { 'kms:EncryptionContextKeys': ['scope', 'record', 'expires'] },
      Null: { 'kms:EncryptionContext:record': 'false', 'kms:EncryptionContext:expires': 'false' } }),
    // A ceiling for this one secret name, including its generated six-character ARN
    // suffix; CFN inline policy and runtime loader bind the actual exact secret ARN.
    allow('DedicatedCurrentSecret', ['secretsmanager:GetSecretValue'],
      arn('secretsmanager', 'secret:marathon-photo/dev/cognito-web-client-??????'),
      { StringEquals: { 'secretsmanager:VersionStage': 'AWSCURRENT', 'aws:ResourceAccount': account } }),
    allow('FrontendLogsOnly', ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'], logs),
    allow('ProductionCacheOnly', ['amplifygen3:ResetCache', 'amplifygen3:StartCacheRevalidation'], deployments),
  ]);
  const cfnStatements = [
    allow('BootstrapVersion', ['ssm:GetParameters'], arn('ssm', 'parameter/cdk-bootstrap/hnb659fds/version')),
    allow('NamedTableConfiguration', ['dynamodb:CreateTable', 'dynamodb:DescribeTable', 'dynamodb:UpdateTable',
      'dynamodb:DescribeTimeToLive', 'dynamodb:UpdateTimeToLive', 'dynamodb:DescribeContinuousBackups',
      'dynamodb:UpdateContinuousBackups', 'dynamodb:TagResource', 'dynamodb:UntagResource', 'dynamodb:ListTagsOfResource'], table),
    allow('TaggedKeyCreate', ['kms:CreateKey'], '*', { StringEquals: { 'aws:RequestedRegion': 'us-east-1',
      'aws:RequestTag/project': 'marathon-photo', 'aws:RequestTag/env': 'dev', 'aws:RequestTag/component': 'web-session',
      'kms:KeySpec': 'SYMMETRIC_DEFAULT', 'kms:KeyUsage': 'ENCRYPT_DECRYPT' } }),
    allow('TaggedKeyConfiguration', ['kms:DescribeKey', 'kms:GetKeyPolicy', 'kms:PutKeyPolicy', 'kms:EnableKeyRotation',
      'kms:GetKeyRotationStatus', 'kms:UpdateKeyDescription', 'kms:TagResource', 'kms:UntagResource', 'kms:ListResourceTags'], keys, owned),
    allow('DynamoManagedEncryption', ['kms:DescribeKey', 'kms:Decrypt', 'kms:GenerateDataKey'], keys, {
      StringEquals: { 'kms:ViaService': 'dynamodb.us-east-1.amazonaws.com', 'kms:CallerAccount': account },
      'ForAnyValue:StringEquals': { 'kms:ResourceAliases': 'alias/aws/dynamodb' } }),
    allow('DynamoManagedGrant', ['kms:CreateGrant'], keys, {
      StringEquals: { 'kms:ViaService': 'dynamodb.us-east-1.amazonaws.com', 'kms:CallerAccount': account },
      'ForAnyValue:StringEquals': { 'kms:ResourceAliases': 'alias/aws/dynamodb' }, Bool: { 'kms:GrantIsForAWSResource': 'true' } }),
    ...[['Gen3Web', 'Gen3Web'], ['Gen3Preview', 'Gen3Preview']].flatMap(([r, b]) => [
      allow('Create' + r, ['iam:CreateRole'], role(r!), { StringEquals: { 'iam:PermissionsBoundary': boundary(b!) } }),
      allow('Configure' + r, ['iam:GetRole', 'iam:DeleteRole', 'iam:UpdateAssumeRolePolicy', 'iam:PutRolePolicy',
        'iam:GetRolePolicy', 'iam:DeleteRolePolicy', 'iam:ListRolePolicies', 'iam:ListAttachedRolePolicies',
        'iam:TagRole', 'iam:UntagRole'], role(r!)),
    ]),
    allow('CfnNamedRoleResolution', ['iam:GetRole', 'iam:DeleteRole'], ['Gen3Web', 'Gen3Preview'].map(n => `arn:aws:iam::${account}:role/MarathonPhotoDev-${n}`)),
    allow('PassOnlyFrontendRoles', ['iam:PassRole'], [role('Gen3Web'), role('Gen3Preview')],
      { StringEquals: { 'iam:PassedToService': 'amplifygen3.amazonaws.com' } }),
    allow('NamedFrontendApp', ['amplifygen3:CreateApp', 'amplifygen3:GetApp', 'amplifygen3:UpdateApp',
      'amplifygen3:ListEnvironments', 'amplifygen3:ListTagsForResource', 'amplifygen3:TagResource', 'amplifygen3:UntagResource'], app),
    allow('PrescribedEnvironmentsOnly', ['amplifygen3:GetEnvironment', 'amplifygen3:UpdateEnvironment',
      'amplifygen3:PutEnvironmentVariables', 'amplifygen3:DeleteEnvironmentVariables', 'amplifygen3:ListEnvironmentVariables',
      'amplifygen3:ListTagsForResource', 'amplifygen3:TagResource', 'amplifygen3:UntagResource'], [env('production'), env('preview')]),
    { Sid: 'NoRuntimeDataOrEscalation', Effect: 'Deny', Action: ['iam:CreatePolicy', 'iam:CreatePolicyVersion',
      'iam:SetDefaultPolicyVersion', 'iam:AttachRolePolicy', 'iam:PutRolePermissionsBoundary', 'iam:DeleteRolePermissionsBoundary',
      'sts:AssumeRole', 'secretsmanager:GetSecretValue',
      'dynamodb:GetItem', 'dynamodb:Scan', 'dynamodb:Query', 'dynamodb:PutItem', 'dynamodb:DeleteItem',
      'amplifygen3:Connect', 'amplifygen3:CreateDeployment', 'signin:*', 'lambda:*', 'ses:*', 'rekognition:*'], Resource: '*' },
    { Sid: 'NoDirectKeyData', Effect: 'Deny', Action: ['kms:Decrypt', 'kms:GenerateDataKey'], Resource: '*',
      Condition: { StringNotEqualsIfExists: { 'kms:ViaService': 'dynamodb.us-east-1.amazonaws.com' } } },
  ];
  const cfn = doc(cfnStatements);
  const stack = arn('cloudformation', 'stack/MarathonPhotoDevHostedWebSessions/*');
  const changeSet = arn('cloudformation', 'changeSet/marathon-photo-gen3-*/*');
  const operator = doc([
    allow('ReviewedFrontendChangeSet', ['cloudformation:CreateChangeSet'], stack,
      { StringEquals: { 'cloudformation:RoleArn': execution } }),
    allow('ChangeSetLifecycle', ['cloudformation:DescribeChangeSet', 'cloudformation:ExecuteChangeSet', 'cloudformation:DeleteChangeSet'], [stack, changeSet]),
    allow('StackEvidence', ['cloudformation:DescribeStacks', 'cloudformation:DescribeStackEvents', 'cloudformation:GetTemplate', 'cloudformation:ListStackResources'], stack),
    allow('PassOnlyFrontendCfn', ['iam:PassRole'], execution, { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } }),
    allow('ExistingFrontendRead', ['amplifygen3:GetApp', 'amplifygen3:ListEnvironments'], app),
    allow('ProductionEnvironmentRead', ['amplifygen3:GetEnvironment', 'amplifygen3:ListAliases', 'amplifygen3:ListEnvironmentVariables', 'amplifygen3:CreateDeployment'], env('production')),
    allow('DeploymentEvidence', ['amplifygen3:GetDeployment'], deployments),
    allow('RuntimeRoleEvidence', ['iam:GetRole', 'iam:ListAttachedRolePolicies'], role('Gen3Web')),
    // CreateSourceUpload/GetSourceUpload have no resource-level IAM support.
    allow('SourceTransferOnly', ['amplifygen3:CreateSourceUpload', 'amplifygen3:GetSourceUpload'], '*', region),
    { Sid: 'CannotAutoCreateOrEscalate', Effect: 'Deny', Action: ['iam:CreateRole', 'iam:AttachRolePolicy',
      'iam:PutRolePolicy', 'iam:PutRolePermissionsBoundary', 'amplifygen3:CreateApp', 'amplifygen3:UpdateApp',
      'amplifygen3:CreateEnvironment', 'amplifygen3:UpdateEnvironment', 'amplifygen3:Connect',
      'amplifygen3:DeleteBackendFromApp', 'signin:*', 'lambda:*', 'ses:*', 'rekognition:*'], Resource: '*' },
  ]);
  // Standard ordinary-stack service trust. Exact account-local PassRole and stack
  // permissions are enforced by the operator policy; do not assume StackSets-only
  // SourceArn context is supplied by an ordinary CloudFormation execution role.
  const trust = doc([{ Effect: 'Allow', Action: 'sts:AssumeRole', Principal: { Service: 'cloudformation.amazonaws.com' } }]);
  const preview = doc([{ Effect: 'Deny', Action: '*', Resource: '*' }]);
  for (const policy of [cfn, runtimeBoundary, preview, operator]) {
    if (JSON.stringify(policy).length > 6144) throw new Error('Managed policy quota exceeded');
  }
  if (operatorPrincipalArn && !new RegExp(`^arn:aws:iam::${account}:(role|user)/[A-Za-z0-9+=,.@_/-]+$`).test(operatorPrincipalArn)) throw new Error('Exact verified operator principal required');
  return { Gen3WebBoundary: runtimeBoundary, Gen3PreviewBoundary: preview, Gen3ExecutionBoundary: cfn,
    Gen3ExecutionPermissions: cfn, Gen3ExecutionTrust: trust, Gen3Operator: operator, Gen3DeployBoundary: operator,
    ...(operatorPrincipalArn ? { Gen3DeployTrust: doc([{ Effect: 'Allow', Action: 'sts:AssumeRole', Principal: { AWS: operatorPrincipalArn } }]) } : {}) };
}
