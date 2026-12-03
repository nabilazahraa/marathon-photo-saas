/** Offline policy documents for a dedicated hosting CFN execution role/ceiling.
 * Foundation/security operators install them only after exact reviewed release.
 * No database administration, data-plane secrets, original objects or Lambda activation.
 */
export interface HostingScope {
  account: string; vpcId: string; privateSubnets: [string, string];
  amplifyAppId?: string; workerAssetKey: string;
  frontendStage?: 'stage1' | 'stage2';
  /** Omit only for the foundation-only change set; child permissions fail closed. */
  gatewayIds?: { apiId: string; vpcLinkId: string };
}
type Statement = { Sid: string; Effect: 'Allow' | 'Deny'; Action: string[]; Resource: string | string[]; Condition?: object };

export function hostedProvisioningPolicies(scope: HostingScope) {
  const webSessions = (scope.frontendStage ?? (scope.amplifyAppId ? 'stage2' : 'stage1')) === 'stage2';
  if (!/^[0-9]{12}$/.test(scope.account) || !/^vpc-[a-f0-9]{8,17}$/.test(scope.vpcId) ||
      scope.privateSubnets.length !== 2 || new Set(scope.privateSubnets).size !== 2 ||
      !scope.privateSubnets.every(s => /^subnet-[a-f0-9]{8,17}$/.test(s)) ||
      (scope.frontendStage !== undefined && !['stage1', 'stage2'].includes(scope.frontendStage)) ||
      (webSessions && !/^d[a-z0-9]{1,19}$/.test(scope.amplifyAppId ?? '')) ||
      (!webSessions && scope.amplifyAppId !== undefined) ||
      (scope.gatewayIds !== undefined && ![scope.gatewayIds.apiId, scope.gatewayIds.vpcLinkId].every(id => typeof id === 'string' && /^[a-z0-9]{6,20}$/.test(id))) ||
      !/^[a-f0-9]{64}\.zip$/.test(scope.workerAssetKey))
    throw new Error('Exact development deployment scope required');
  const arn = (service: string, resource: string) => `arn:aws:${service}:us-east-1:${scope.account}:${resource}`;
  const iam = (resource: string) => `arn:aws:iam::${scope.account}:${resource}`;
  const role = (name: string) => iam(`role/marathon-photo/dev/MarathonPhotoDev-${name}`);
  const ceiling = (name: string) => iam(`policy/marathon-photo/dev/${name}Boundary`);
  const region = { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } };
  const createTags = { StringEquals: { 'aws:RequestedRegion': 'us-east-1',
    'aws:RequestTag/project': 'marathon-photo', 'aws:RequestTag/env': 'dev' } };
  const owned = { StringEquals: { 'aws:RequestedRegion': 'us-east-1',
    'aws:ResourceTag/project': 'marathon-photo', 'aws:ResourceTag/env': 'dev' } };
  const allow = (Sid: string, Action: string[], Resource: string | string[], Condition?: object): Statement =>
    ({ Sid, Effect: 'Allow', Action, Resource, ...(Condition ? { Condition } : {}) });
  const cluster = arn('ecs', 'cluster/marathon-photo-dev');
  const service = arn('ecs', 'service/marathon-photo-dev/marathon-photo-dev-api');
  const tasks = ['api', 'initialize'].map(n => arn('ecs', `task-definition/marathon-photo-dev-${n}:*`));
  const repository = arn('ecr', 'repository/marathon-photo-dev-api');
  const alb = arn('elasticloadbalancing', 'loadbalancer/app/marathon-photo-dev-api/*');
  const listener = arn('elasticloadbalancing', 'listener/app/marathon-photo-dev-api/*/*');
  const targets = arn('elasticloadbalancing', 'targetgroup/marathon-photo-dev-api/*');
  const groups = arn('ec2', 'security-group/*');
  const table = arn('dynamodb', 'table/marathon-photo-dev-web-auth');
  const kms = arn('kms', 'key/*');
  const locator = arn('secretsmanager', 'secret:marathon-photo/dev/locator-*');
  const roleNames = ['TaskExecution', 'Initializer', ...(webSessions ? ['WebSession'] : [])];
  // HTTP API children do not inherit API tags for ABAC. Pin generated IDs after
  // the foundation-only change set; never grant /apis/*/routes or integrations.
  const gatewayArn = (path: string) => `arn:aws:apigateway:us-east-1::${path}`;
  const api = gatewayArn('/apis/' + (scope.gatewayIds?.apiId ?? '*'));
  const link = gatewayArn('/vpclinks/' + (scope.gatewayIds?.vpcLinkId ?? '*'));
  const gatewayCreate = allow('TaggedGatewayFoundation', ['apigateway:POST'], [gatewayArn('/apis'), gatewayArn('/vpclinks')], {
    StringEquals: { 'aws:RequestTag/project': 'marathon-photo', 'aws:RequestTag/env': 'dev', 'aws:RequestTag/component': 'hosted-api' },
    StringEqualsIfExists: { 'apigateway:Request/ApiName': 'marathon-photo-dev-api' },
  });
  const gatewayRoot = allow('OwnedGatewayFoundation', ['apigateway:GET', 'apigateway:PATCH', 'apigateway:DELETE'], [api, link], {
    StringEquals: { 'aws:ResourceTag/project': 'marathon-photo', 'aws:ResourceTag/env': 'dev', 'aws:ResourceTag/component': 'hosted-api' },
  });
  const gatewayChildren = scope.gatewayIds ? [allow('ExactGatewayChildren',
    ['apigateway:GET', 'apigateway:POST', 'apigateway:PATCH', 'apigateway:DELETE'],
    ['integrations', 'routes', 'stages'].flatMap(path => [api + '/' + path, api + '/' + path + '/*']))] : [];
  // IAM '*' also matches '/'. Root tag conditions alone would allow lifecycle
  // calls on directly tagged stages. Deny every child until IDs are pinned.
  const foundationChildDeny: Statement[] = scope.gatewayIds ? [] : [{
    Sid: 'DenyUnpinnedGatewayChildren', Effect: 'Deny', Action: ['apigateway:*'],
    Resource: [gatewayArn('/apis/*/*'), gatewayArn('/vpclinks/*/*')],
  }];
  // CloudFormation resolves the existing CDK bootstrap version SSM parameter
  // under its execution role even for the repository-only Stage1 change set.
  const bootstrapVersionRead = allow('BootstrapVersionRead', ['ssm:GetParameters'],
    arn('ssm', 'parameter/cdk-bootstrap/hnb659fds/version'));
  const execution: Statement[] = [
    allow('DiscoveryWithoutData', ['ec2:DescribeVpcs', 'ec2:DescribeSubnets', 'ec2:DescribeSecurityGroups',
      'ec2:DescribeSecurityGroupRules', 'ec2:DescribeAvailabilityZones',
      'elasticloadbalancing:DescribeLoadBalancers', 'elasticloadbalancing:DescribeLoadBalancerAttributes',
      'elasticloadbalancing:DescribeListeners', 'elasticloadbalancing:DescribeTargetGroups',
      'elasticloadbalancing:DescribeTargetGroupAttributes', 'elasticloadbalancing:DescribeTags',
      'cloudformation:ListExports'], '*', region),
    allow('ClusterCreate', ['ecs:CreateCluster'], cluster, createTags),
    allow('ClusterLifecycle', ['ecs:DescribeClusters', 'ecs:DeleteCluster', 'ecs:UpdateClusterSettings',
      'ecs:TagResource', 'ecs:UntagResource', 'ecs:ListTagsForResource'], cluster),
    allow('TaskDefinitions', ['ecs:RegisterTaskDefinition', 'ecs:DeregisterTaskDefinition',
      'ecs:DescribeTaskDefinition', 'ecs:TagResource', 'ecs:UntagResource', 'ecs:ListTagsForResource'], tasks),
    allow('PrivateServiceCreate', ['ecs:CreateService'], service, {
      ArnEquals: { 'ecs:cluster': cluster }, Bool: { 'ecs:auto-assign-public-ip': 'false', 'ecs:enable-execute-command': 'false' },
      ArnLike: { 'ecs:task-definition': tasks[0] },
      'ForAllValues:StringEquals': { 'ecs:subnet': scope.privateSubnets }, Null: { 'ecs:subnet': 'false' },
    }),
    allow('ServiceUpdate', ['ecs:UpdateService'], service, {
      BoolIfExists: { 'ecs:auto-assign-public-ip': 'false', 'ecs:enable-execute-command': 'false' },
      ArnLikeIfExists: { 'ecs:task-definition': tasks[0] },
      'ForAllValues:StringEquals': { 'ecs:subnet': scope.privateSubnets },
    }),
    allow('ServiceReadRollbackTags', ['ecs:DescribeServices', 'ecs:DeleteService', 'ecs:TagResource',
      'ecs:UntagResource', 'ecs:ListTagsForResource'], service),
    allow('RepositoryCreate', ['ecr:CreateRepository'], repository, createTags),
    allow('RepositoryConfiguration', ['ecr:DescribeRepositories', 'ecr:PutImageTagMutability',
      'ecr:PutImageScanningConfiguration', 'ecr:TagResource', 'ecr:UntagResource', 'ecr:ListTagsForResource'], repository),
    allow('CreateVpcBoundGroups', ['ec2:CreateSecurityGroup'], [groups, arn('ec2', `vpc/${scope.vpcId}`)], createTags),
    allow('TagGroupsOnCreate', ['ec2:CreateTags'], groups, { StringEquals: { 'ec2:CreateAction': 'CreateSecurityGroup',
      'aws:RequestTag/project': 'marathon-photo', 'aws:RequestTag/env': 'dev' } }),
    allow('OwnedGroupLifecycle', ['ec2:AuthorizeSecurityGroupIngress', 'ec2:AuthorizeSecurityGroupEgress',
      'ec2:RevokeSecurityGroupIngress', 'ec2:RevokeSecurityGroupEgress', 'ec2:DeleteSecurityGroup',
      'ec2:CreateTags', 'ec2:DeleteTags'], groups, { ...owned, ArnEquals: { 'ec2:Vpc': arn('ec2', `vpc/${scope.vpcId}`) } }),
    allow('NamedLoadBalancer', ['elasticloadbalancing:CreateLoadBalancer', 'elasticloadbalancing:DeleteLoadBalancer',
      'elasticloadbalancing:ModifyLoadBalancerAttributes', 'elasticloadbalancing:SetSecurityGroups',
      'elasticloadbalancing:SetSubnets', 'elasticloadbalancing:AddTags', 'elasticloadbalancing:RemoveTags'], alb),
    allow('PrivateHttpListener', ['elasticloadbalancing:CreateListener', 'elasticloadbalancing:ModifyListener',
      'elasticloadbalancing:DeleteListener', 'elasticloadbalancing:AddTags', 'elasticloadbalancing:RemoveTags'], [alb, listener]),
    allow('NamedTargetGroup', ['elasticloadbalancing:CreateTargetGroup', 'elasticloadbalancing:ModifyTargetGroup',
      'elasticloadbalancing:ModifyTargetGroupAttributes', 'elasticloadbalancing:DeleteTargetGroup',
      'elasticloadbalancing:AddTags', 'elasticloadbalancing:RemoveTags'], targets),
    allow('RuntimeLogs', ['logs:CreateLogGroup', 'logs:DescribeLogStreams', 'logs:PutRetentionPolicy',
      'logs:TagResource', 'logs:UntagResource', 'logs:ListTagsForResource'], [
      arn('logs', 'log-group:MarathonPhotoDev-HostedRuntime-v1'), arn('logs', 'log-group:MarathonPhotoDev-HostedRuntime-v1:*')]),
    allow('LocatorCreate', ['secretsmanager:CreateSecret'], locator, createTags),
    allow('LocatorConfiguration', ['secretsmanager:DescribeSecret', 'secretsmanager:UpdateSecret',
      'secretsmanager:TagResource', 'secretsmanager:UntagResource'], locator, owned),
    allow('LocatorRandomValue', ['secretsmanager:GetRandomPassword'], '*', region),
    allow('SessionTable', ['dynamodb:CreateTable', 'dynamodb:DescribeTable', 'dynamodb:UpdateTable',
      'dynamodb:UpdateTimeToLive', 'dynamodb:DescribeTimeToLive', 'dynamodb:DescribeContinuousBackups',
      'dynamodb:UpdateContinuousBackups', 'dynamodb:TagResource', 'dynamodb:UntagResource', 'dynamodb:ListTagsOfResource'], table),
    allow('SessionKeyCreate', ['kms:CreateKey'], '*', { StringEquals: { ...createTags.StringEquals,
      'aws:RequestTag/component': 'web-session', 'kms:KeySpec': 'SYMMETRIC_DEFAULT', 'kms:KeyUsage': 'ENCRYPT_DECRYPT' } }),
    allow('OwnedSessionKeyConfiguration', ['kms:DescribeKey', 'kms:GetKeyPolicy', 'kms:PutKeyPolicy',
      'kms:EnableKeyRotation', 'kms:DisableKeyRotation', 'kms:GetKeyRotationStatus', 'kms:UpdateKeyDescription',
      'kms:TagResource', 'kms:UntagResource', 'kms:ListResourceTags'], kms, { StringEquals: {
        ...owned.StringEquals, 'aws:ResourceTag/component': 'web-session' } }),
    ...roleNames.flatMap(name => [
      allow('Create' + name, ['iam:CreateRole'], role(name), { StringEquals: { 'iam:PermissionsBoundary': ceiling(name) } }),
      allow('Manage' + name, ['iam:GetRole', 'iam:DeleteRole', 'iam:UpdateAssumeRolePolicy', 'iam:PutRolePolicy',
        'iam:GetRolePolicy', 'iam:DeleteRolePolicy', 'iam:ListRolePolicies', 'iam:TagRole', 'iam:UntagRole'], role(name)),
    ]),
    allow('ApiLocatorInlinePolicy', ['iam:GetRole', 'iam:PutRolePolicy', 'iam:DeleteRolePolicy', 'iam:GetRolePolicy'], role('DemoApi')),
    allow('OnlyEcsRuntimePassRole', ['iam:PassRole'], ['DemoApi', 'TaskExecution', 'Initializer'].map(role),
      { StringEquals: { 'iam:PassedToService': 'ecs-tasks.amazonaws.com' } }),
    gatewayCreate, gatewayRoot, ...gatewayChildren, ...foundationChildDeny,
    ...(!webSessions ? [bootstrapVersionRead] : []),
  ].filter(s => webSessions || !['SessionTable', 'SessionKeyCreate', 'OwnedSessionKeyConfiguration'].includes(s.Sid));
  const stackArns = ['HostedRuntime', ...(webSessions ? ['HostedWebSessions'] : [])].map(name => arn('cloudformation', `stack/MarathonPhotoDev${name}/*`));
  const executionRole = role('HostedExecution');
  const changeSets = arn('cloudformation', 'changeSet/marathon-photo-hosted-*/*');
  const asset = `arn:aws:s3:::cdk-hnb659fds-assets-${scope.account}-us-east-1/${scope.workerAssetKey}`;
  const policy = (Statement: Statement[]) => ({ Version: '2012-10-17', Statement });
  // Managed policies have a 6144-character limit. Exact identity grants are
  // sharded, never emitted as an oversized inline policy or managed boundary.
  const shards: Statement[][] = [[]];
  for (const statement of execution) {
    const current = shards[shards.length - 1]!;
    if (JSON.stringify(policy([...current, statement])).length > 6000) shards.push([statement]);
    else current.push(statement);
  }
  const withoutSid = ({ Sid, ...original }: Statement) => {
    const statement = JSON.parse(JSON.stringify(original));
    // Region is already pinned by every resource ARN here. The identity policy
    // retains tag checks on the exact named locator secret as well.
    if (statement.Resource !== '*' && statement.Condition?.StringEquals)
      delete statement.Condition.StringEquals['aws:RequestedRegion'];
    if (['LocatorCreate', 'LocatorConfiguration'].includes(Sid)) delete statement.Condition;
    // This is a resource ceiling, intersected with the unchanged finite identity
    // statements. Compact named-resource service ceilings keep Stage2 below the
    // 6144-byte boundary limit after adding the generated HTTPS edge.
    if (Sid === 'SessionTable') statement.Action = ['dynamodb:*'];
    if (Sid === 'RuntimeLogs') statement.Action = ['logs:*'];
    if (['TaggedGatewayFoundation', 'OwnedGatewayFoundation'].includes(Sid)) delete statement.Condition;
    return statement;
  };
  const boundary = {
    Version: '2012-10-17',
    Statement: [
      // A resource ceiling; precise allowed calls/conditions remain in the
      // immutable reviewed identity shards. Data-plane access stays excluded.
      { Effect: 'Allow', Action: ['ec2:Describe*', 'elasticloadbalancing:Describe*', 'cloudformation:ListExports'], Resource: '*', Condition: region },
      // Service-prefixed actions only match their own ARN types. Consolidation
      // leaves the effective ECS/ELB/ECR ceiling unchanged and fits IAM's quota.
      { Effect: 'Allow', Action: ['ecs:*', 'elasticloadbalancing:*', 'ecr:*'],
        Resource: [cluster, service, ...tasks, alb, listener, targets, repository] },
      ...[gatewayCreate, gatewayRoot].map(withoutSid),
      ...(scope.gatewayIds ? [{ Effect: 'Allow', Action: ['apigateway:GET', 'apigateway:POST', 'apigateway:PATCH', 'apigateway:DELETE'],
        Resource: [api + '/*'] }] : []),
      ...execution.filter(s => ['CreateVpcBoundGroups', 'TagGroupsOnCreate', 'OwnedGroupLifecycle',
        'RuntimeLogs', 'LocatorCreate', 'LocatorConfiguration', 'LocatorRandomValue', 'SessionTable',
        'SessionKeyCreate', 'OwnedSessionKeyConfiguration',
        'ApiLocatorInlinePolicy', 'OnlyEcsRuntimePassRole'].includes(s.Sid)).map(withoutSid),
      { Effect: 'Allow', Action: ['iam:CreateRole'], Resource: roleNames.map(role),
        Condition: { StringEquals: { 'iam:PermissionsBoundary': roleNames.map(ceiling) } } },
      { Effect: 'Allow', Action: ['iam:GetRole', 'iam:DeleteRole', 'iam:UpdateAssumeRolePolicy', 'iam:PutRolePolicy',
        'iam:GetRolePolicy', 'iam:DeleteRolePolicy', 'iam:ListRolePolicies', 'iam:TagRole', 'iam:UntagRole'],
      Resource: roleNames.map(role) },
      { Effect: 'Deny', Action: ['secretsmanager:GetSecretValue', 'kms:Decrypt', 'dynamodb:GetItem',
        'dynamodb:Scan', 'dynamodb:Query', 'dynamodb:BatchGetItem', 'ecs:RunTask', 'ecs:ExecuteCommand',
        'ecr:SetRepositoryPolicy', 'ecr:DeleteRepository', 'iam:PutRolePermissionsBoundary',
        'iam:DeleteRolePermissionsBoundary', 'iam:AttachRolePolicy', 'sts:AssumeRole'], Resource: '*' },
      ...(!webSessions ? [withoutSid(bootstrapVersionRead)] : []),
    ],
  };
  if (JSON.stringify(boundary).length > 6144 || shards.length > 10) throw new Error('Hosting policy quota exceeded: ' + JSON.stringify(boundary).length);
  return {
    HostingExecutionPolicies: shards.map(policy), HostingExecutionBoundary: boundary,
    HostingChangeSetOperator: policy([
      allow('CreateScopedChangeSet', ['cloudformation:CreateChangeSet'], stackArns,
        { StringEquals: { 'cloudformation:RoleArn': executionRole } }),
      allow('ReviewedChangeSetLifecycle', ['cloudformation:DescribeChangeSet', 'cloudformation:DeleteChangeSet',
        'cloudformation:ExecuteChangeSet'], [changeSets, ...stackArns]),
      allow('StackEvidence', ['cloudformation:DescribeStacks', 'cloudformation:DescribeStackEvents',
        'cloudformation:GetTemplate', 'cloudformation:ListStackResources'], stackArns),
      allow('CfnPassRole', ['iam:PassRole'], executionRole, { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } }),
    ]),
    BoundarySecurityOperator: policy([allow('ExactNewBoundaryVersions', ['iam:CreatePolicy', 'iam:GetPolicy',
      'iam:GetPolicyVersion', 'iam:ListPolicyVersions', 'iam:CreatePolicyVersion', 'iam:SetDefaultPolicyVersion',
      'iam:DeletePolicyVersion', 'iam:TagPolicy'], [...roleNames, 'HostedExecution'].map(ceiling))]),
    GatewayServiceLinkedRole: policy([allow('OnlyGatewayServiceLinkedRole', ['iam:CreateServiceLinkedRole'],
      iam('role/aws-service-role/ops.apigateway.amazonaws.com/AWSServiceRoleForAPIGateway'),
      { StringEquals: { 'iam:AWSServiceName': 'ops.apigateway.amazonaws.com' } })]),
    WorkerAssetPublisher: policy([
      allow('OnlySealedCodeAsset', ['s3:PutObject'], asset),
      allow('AssetBucketLocation', ['s3:GetBucketLocation'], asset.slice(0, asset.lastIndexOf('/'))),
    ]),
    ProcessingCodeAssetReader: policy([allow('OnlySealedCodeRead', ['s3:GetObject'], asset)]),
    ...(webSessions ? { AmplifyComputeBinding: policy([
      allow('OnlySelectedApp', ['amplify:GetApp', 'amplify:UpdateApp'], arn('amplify', `apps/${scope.amplifyAppId}`)),
      allow('OnlySsrPassRole', ['iam:PassRole'], role('WebSession'), { StringEquals: { 'iam:PassedToService': 'amplify.amazonaws.com' } }),
    ]) } : {}),
  };
}
