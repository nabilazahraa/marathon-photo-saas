import { CfnCondition, CfnParameter, CfnRule, Fn, Aws, Stack, StackProps, Tags, aws_iam as iam, aws_stepfunctions as sfn } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { RestrictedDevelopmentSynthesizer } from './stack-contracts';

// P6-002: the role GitHub Actions assumes (OIDC, no stored keys) to deploy the API image and
// the website to the hosted development stack. Only a job in the protected `hosted-dev`
// GitHub environment of this repository can assume it; that environment allows only `main`
// and needs a reviewer's approval, which is the recorded production_aws decision for that
// deployment (owner decision, nabilazahraa, 11 Dec 2026).
export const DEPLOY = {
  account: '089296488629',
  region: 'us-east-1',
  repository: 'nabilazahraa/marathon-photo-saas',
  // GitHub immutable OIDC subject for this repository (use_immutable_subject: owner id 78802762,
  // repository id 1461280462). It cannot be matched by a recreated or renamed repository.
  oidcSubjectRepository: 'nabilazahraa@78802762/marathon-photo-saas@1461280462',
  environment: 'hosted-dev',
  roleName: 'MarathonPhotoDev-GitHubDeploy',
  ecrRepository: 'marathon-photo-dev-api',
  cluster: 'marathon-photo-dev',
  service: 'marathon-photo-dev-api',
  hostedExecutionRole: 'marathon-photo/dev/MarathonPhotoDev-HostedExecution',
  readStacks: ['MarathonPhotoDevSecurityFoundation', 'MarathonPhotoDevApplication', 'MarathonPhotoDevHostedRuntime',
    'MarathonPhotoDevProcessing'],
  apiStack: 'MarathonPhotoDevHostedRuntime',
  changeSetPrefixes: ['deploy-api-', 'deploy-rollback-'],
  webApp: 'marathon-photo-dev-web',
  // P6-002 part 2: migrations. The state machine is the only thing the deploy role can ask to
  // migrate; it runs one task of the API family with a fixed command and the Initializer role.
  migrationStarter: 'MarathonPhotoDev-MigrationStarter',
  migrationStarterRole: 'MarathonPhotoDev-MigrationStarter',
  taskFamily: 'marathon-photo-dev-api',
  initializerRole: 'marathon-photo/dev/MarathonPhotoDev-Initializer',
  taskExecutionRole: 'marathon-photo/dev/MarathonPhotoDev-TaskExecution',
  subnets: ['subnet-034ff821b07720017', 'subnet-0d0d1a6adf9478a20'],
  securityGroups: ['sg-0d63edd776e333aa7', 'sg-0b8f7a91c7df2b48f'],
  migrationCommand: ['/app/.venv/bin/python', '/app/operators/pipeline_migration_task.py'],
  migrationTimeoutSeconds: 1200,
  processingQueue: 'marathon-photo-dev-processing',
  runtimeLogGroup: 'MarathonPhotoDev-HostedRuntime-v1',
  // P6-002 worker deploys (owner decision, nabilazahraa, 15 Dec 2026): the pipeline uploads the
  // sealed worker ZIP under its SHA-256 name and moves only WorkerPackageKey on the Processing
  // stack, through a CloudFormation role that can only update those two functions' code.
  workerStack: 'MarathonPhotoDevProcessing',
  workerChangeSetPrefix: 'deploy-worker-',
  workerExecutionRole: 'MarathonPhotoDev-WorkerDeployExecution',
  workerRole: 'marathon-photo/dev/MarathonPhotoDev-Worker',
  workerFunctions: ['marathon-photo-dev-worker', 'marathon-photo-dev-upload-cleanup'],
  workerSchedule: 'marathon-photo-dev-upload-cleanup',
  workerLogGroup: 'MarathonPhotoDev-WorkerLogs-v1',
  workerPackageBucket: 'cdk-hnb659fds-assets-089296488629-us-east-1',
  // The only prefix the pipeline may write or read in that shared bucket: CDK asset keys have
  // none, so the deploy role cannot plant an object a later CDK asset of another stack would use.
  workerPackagePrefix: 'p6-002-worker/',
} as const;

const OIDC_HOST = 'token.actions.githubusercontent.com';

export class DeployPipelineStack extends Stack {
  constructor(scope: Construct, id = 'MarathonPhotoDevDeployPipeline', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevDeployPipeline' || (props.stackName && props.stackName !== id)
      || (props.env?.region && props.env.region !== DEPLOY.region) || props.synthesizer) {
      throw new Error('Deploy pipeline stack identity, region and synthesizer are fixed');
    }
    super(scope, id, { ...props, stackName: id, env: { ...props.env, region: DEPLOY.region },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    for (const [key, value] of Object.entries({ project: 'marathon-photo', env: 'dev', task: 'P6-002' })) Tags.of(this).add(key, value);

    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    const approval = new CfnParameter(this, 'DeploymentApprovalReference', { type: 'String', minLength: 1, maxLength: 120,
      allowedPattern: '[A-Za-z0-9_:/.-]+', description: 'Non-sensitive reference to the recorded production_aws decision; a reference is not approval.' });
    const existing = new CfnParameter(this, 'ExistingGitHubOidcProviderArn', { type: 'String', default: '',
      allowedPattern: `(|arn:aws:iam::[0-9]{12}:oidc-provider/${OIDC_HOST})`,
      description: 'Empty creates the GitHub OIDC provider; otherwise the ARN of the one already in the account.' });
    new CfnRule(this, 'ApprovedDevelopmentTarget', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved development account only.' },
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, DEPLOY.account), assertDescription: 'Development account only.' },
      { assert: Fn.conditionEquals(Aws.REGION, DEPLOY.region), assertDescription: 'Development region is us-east-1.' },
    ] });
    const create = new CfnCondition(this, 'CreateGitHubOidcProvider', { expression: Fn.conditionEquals(existing.valueAsString, '') });
    const provider = new iam.CfnOIDCProvider(this, 'GitHubOidcProvider', {
      url: `https://${OIDC_HOST}`, clientIdList: ['sts.amazonaws.com'],
    });
    provider.cfnOptions.condition = create;
    const providerArn = Fn.conditionIf(create.logicalId, provider.attrArn, existing.valueAsString);

    new iam.CfnRole(this, 'GitHubDeployRole', {
      roleName: DEPLOY.roleName, path: '/marathon-photo/dev/', maxSessionDuration: 7200,
      description: 'P6-002: GitHub Actions deploys of the API image and website (hosted-dev environment on main only)',
      assumeRolePolicyDocument: { Version: '2012-10-17', Statement: [{
        Effect: 'Allow', Action: 'sts:AssumeRoleWithWebIdentity', Principal: { Federated: providerArn },
        Condition: { StringEquals: {
          [`${OIDC_HOST}:aud`]: 'sts.amazonaws.com',
          [`${OIDC_HOST}:sub`]: `repo:${DEPLOY.oidcSubjectRepository}:environment:${DEPLOY.environment}`,
        } },
      }] },
      tags: [{ key: 'deployment-approval', value: approval.valueAsString }],
      policies: [{ policyName: 'Deploy', policyDocument: { Version: '2012-10-17', Statement: deployStatements() } }],
    });

    const starterRole = new iam.CfnRole(this, 'MigrationStarterRole', {
      roleName: DEPLOY.migrationStarterRole, path: '/marathon-photo/dev/',
      description: 'P6-002: runs the private migration task of the API family with a fixed command',
      assumeRolePolicyDocument: { Version: '2012-10-17', Statement: [{
        Effect: 'Allow', Action: 'sts:AssumeRole', Principal: { Service: 'states.amazonaws.com' },
        Condition: {
          StringEquals: { 'aws:SourceAccount': DEPLOY.account },
          ArnLike: { 'aws:SourceArn': `arn:aws:states:${DEPLOY.region}:${DEPLOY.account}:stateMachine:${DEPLOY.migrationStarter}` },
        },
      }] },
      tags: [{ key: 'deployment-approval', value: approval.valueAsString }],
      policies: [{ policyName: 'Start', policyDocument: { Version: '2012-10-17', Statement: starterStatements() } }],
    });
    new iam.CfnRole(this, 'WorkerDeployExecutionRole', {
      roleName: DEPLOY.workerExecutionRole, path: '/marathon-photo/dev/',
      description: 'P6-002: CloudFormation role for worker package changes only (Processing stack, two functions)',
      assumeRolePolicyDocument: { Version: '2012-10-17', Statement: [{
        Effect: 'Allow', Action: 'sts:AssumeRole', Principal: { Service: 'cloudformation.amazonaws.com' },
      }] },
      tags: [{ key: 'deployment-approval', value: approval.valueAsString }],
      policies: [{ policyName: 'WorkerCode', policyDocument: { Version: '2012-10-17', Statement: workerExecutionStatements() } }],
    });
    const machine = new sfn.CfnStateMachine(this, 'MigrationStarter', {
      stateMachineName: DEPLOY.migrationStarter, stateMachineType: 'STANDARD',
      roleArn: starterRole.attrArn, definitionString: JSON.stringify(migrationDefinition()),
      tags: [{ key: 'deployment-approval', value: approval.valueAsString }],
    });
    machine.addDependency(starterRole);
  }
}

/** The fixed migration request: only the task definition (API family) comes from the input. */
export function migrationDefinition(): Record<string, unknown> {
  const { account, region } = DEPLOY;
  return {
    Comment: 'P6-002: run the private migration task of one API task definition',
    StartAt: 'CheckInput',
    States: {
      CheckInput: { Type: 'Choice', Default: 'RefuseInput', Choices: [{
        Variable: '$.taskDefinition',
        StringMatches: `arn:aws:ecs:${region}:${account}:task-definition/${DEPLOY.taskFamily}:*`,
        Next: 'Migrate',
      }] },
      RefuseInput: { Type: 'Fail', Error: 'task_definition_not_api_family' },
      Migrate: {
        Type: 'Task', Resource: 'arn:aws:states:::ecs:runTask.sync', TimeoutSeconds: DEPLOY.migrationTimeoutSeconds,
        Parameters: {
          Cluster: `arn:aws:ecs:${region}:${account}:cluster/${DEPLOY.cluster}`,
          'TaskDefinition.$': '$.taskDefinition',
          LaunchType: 'FARGATE', PlatformVersion: '1.4.0', EnableExecuteCommand: false,
          NetworkConfiguration: { AwsvpcConfiguration: {
            Subnets: [...DEPLOY.subnets], SecurityGroups: [...DEPLOY.securityGroups], AssignPublicIp: 'DISABLED' } },
          Overrides: {
            TaskRoleArn: `arn:aws:iam::${account}:role/${DEPLOY.initializerRole}`,
            ContainerOverrides: [{ Name: 'api', Command: [...DEPLOY.migrationCommand] }],
          },
        },
        ResultSelector: { 'taskArn.$': '$.TaskArn' },
        End: true,
      },
    },
  };
}

/** The state machine role: run and watch tasks of the API family on the cluster; nothing else. */
export function starterStatements(): Record<string, unknown>[] {
  const { account, region } = DEPLOY;
  const cluster = `arn:aws:ecs:${region}:${account}:cluster/${DEPLOY.cluster}`;
  return [
    { Sid: 'RunMigrationTask', Effect: 'Allow', Action: 'ecs:RunTask',
      Resource: `arn:aws:ecs:${region}:${account}:task-definition/${DEPLOY.taskFamily}:*`,
      Condition: { ArnEquals: { 'ecs:cluster': cluster } } },
    { Sid: 'WatchMigrationTask', Effect: 'Allow', Action: ['ecs:DescribeTasks', 'ecs:StopTask'],
      Resource: `arn:aws:ecs:${region}:${account}:task/${DEPLOY.cluster}/*`,
      Condition: { ArnEquals: { 'ecs:cluster': cluster } } },
    { Sid: 'PassTaskRoles', Effect: 'Allow', Action: 'iam:PassRole',
      Resource: [DEPLOY.initializerRole, DEPLOY.taskExecutionRole].map(r => `arn:aws:iam::${account}:role/${r}`),
      Condition: { StringEquals: { 'iam:PassedToService': 'ecs-tasks.amazonaws.com' } } },
    { Sid: 'SyncTaskEvents', Effect: 'Allow', Action: ['events:PutTargets', 'events:PutRule', 'events:DescribeRule'],
      Resource: `arn:aws:events:${region}:${account}:rule/StepFunctionsGetEventsForECSTaskRule` },
  ];
}

/** What CloudFormation needs to change the two worker functions' code (the Lambda and
 * schedule resource handlers' update and read calls) and nothing else: it cannot create,
 * delete or replace resources, change IAM, or touch another function. A change set from the
 * deploy role runs with this role, so even a template other than the reused live one could
 * do no more. */
export function workerExecutionStatements(): Record<string, unknown>[] {
  const { account, region } = DEPLOY;
  const functions = DEPLOY.workerFunctions.map(f => `arn:aws:lambda:${region}:${account}:function:${f}`);
  return [
    { Sid: 'WorkerFunctionCode', Effect: 'Allow', Resource: functions,
      Action: ['lambda:GetFunction', 'lambda:GetFunctionConfiguration', 'lambda:UpdateFunctionCode',
        'lambda:UpdateFunctionConfiguration', 'lambda:GetFunctionCodeSigningConfig', 'lambda:GetFunctionRecursionConfig',
        'lambda:GetRuntimeManagementConfig', 'lambda:GetFunctionScalingConfig', 'lambda:GetPolicy', 'lambda:ListTags'] },
    // UpdateFunctionConfiguration names the functions' existing role; only that role, only to Lambda.
    { Sid: 'PassExistingWorkerRole', Effect: 'Allow', Action: 'iam:PassRole',
      Resource: `arn:aws:iam::${account}:role/${DEPLOY.workerRole}`,
      Condition: { StringEquals: { 'iam:PassedToService': 'lambda.amazonaws.com' } } },
    { Sid: 'WorkerPackageRead', Effect: 'Allow', Action: ['s3:GetObject', 's3:GetObjectVersion'],
      Resource: `arn:aws:s3:::${DEPLOY.workerPackageBucket}/${DEPLOY.workerPackagePrefix}*` },
    // The functions' VPC settings are validated on update.
    { Sid: 'WorkerNetworkRead', Effect: 'Allow', Resource: '*', Condition: { StringEquals: { 'aws:RequestedRegion': region } },
      Action: ['ec2:DescribeSecurityGroups', 'ec2:DescribeSubnets', 'ec2:DescribeVpcs'] },
    { Sid: 'CleanupScheduleRead', Effect: 'Allow', Action: ['events:DescribeRule', 'events:ListTargetsByRule', 'events:ListTagsForResource'],
      Resource: `arn:aws:events:${region}:${account}:rule/${DEPLOY.workerSchedule}` },
    // CloudFormation reads the worker role on every Processing update (its WorkerRoleArn output
    // and the role's resources; CloudTrail of the attended releases of 15 December 2026).
    { Sid: 'WorkerRoleRead', Effect: 'Allow', Resource: `arn:aws:iam::${account}:role/${DEPLOY.workerRole}`,
      Action: ['iam:GetRole', 'iam:GetRolePolicy', 'iam:ListAttachedRolePolicies', 'iam:ListRolePolicies'] },
    // The worker policy's GetAtt WorkerLogs.Arn is resolved with this role; denied, CloudFormation
    // lists the whole worker policy as changing (pre-check of 15 December 2026, CloudTrail:
    // logs:DescribeLogGroups on log-group::log-stream:). Read-only account-level metadata; log-group:*
    // covers both request forms (with and without logGroupIdentifiers).
    { Sid: 'WorkerLogGroupRead', Effect: 'Allow', Action: 'logs:DescribeLogGroups',
      Resource: `arn:aws:logs:${region}:${account}:log-group:*` },
    // Then it reads the worker log group's tags (same CloudTrail comparison with the CDK role).
    { Sid: 'WorkerLogGroupTags', Effect: 'Allow', Action: 'logs:ListTagsForResource',
      Resource: [`arn:aws:logs:${region}:${account}:log-group:${DEPLOY.workerLogGroup}`,
        `arn:aws:logs:${region}:${account}:log-group:${DEPLOY.workerLogGroup}:*`] },
    // The Processing template's CDK BootstrapVersion parameter is an SSM parameter type,
    // resolved with this role when the change set is created (run 49569724303 failed here).
    { Sid: 'BootstrapVersionRead', Effect: 'Allow', Action: 'ssm:GetParameters',
      Resource: `arn:aws:ssm:${region}:${account}:parameter/cdk-bootstrap/hnb659fds/version` },
  ];
}

/** Least privilege for scripts/deploy (infra/operations/p6-002/deploy.py); nothing else. */
export function deployStatements(): Record<string, unknown>[] {
  const { account, region } = DEPLOY;
  const inRegion = { StringEquals: { 'aws:RequestedRegion': region } };
  const stack = (name: string) => `arn:aws:cloudformation:${region}:${account}:stack/${name}/*`;
  const app = `arn:aws:amplifygen3:${region}:${account}:app/${DEPLOY.webApp}`;
  const environment = `${app}/environment/production`;
  const changeSets = DEPLOY.changeSetPrefixes.map(p => `${p}*`);
  const changeSetArns = changeSets.map(c => `arn:aws:cloudformation:${region}:${account}:changeSet/${c}/*`);
  const apiStack = [stack(DEPLOY.apiStack), ...changeSetArns];
  const workerChangeSet = `${DEPLOY.workerChangeSetPrefix}*`;
  const workerStack = [stack(DEPLOY.workerStack), `arn:aws:cloudformation:${region}:${account}:changeSet/${workerChangeSet}/*`];
  const workerExecution = `arn:aws:iam::${account}:role/marathon-photo/dev/${DEPLOY.workerExecutionRole}`;
  const workerPackages = `arn:aws:s3:::${DEPLOY.workerPackageBucket}/${DEPLOY.workerPackagePrefix}*`;
  return [
    { Sid: 'ApiImagePublish', Effect: 'Allow', Resource: `arn:aws:ecr:${region}:${account}:repository/${DEPLOY.ecrRepository}`,
      Action: ['ecr:DescribeRepositories', 'ecr:DescribeImages', 'ecr:BatchGetImage', 'ecr:BatchCheckLayerAvailability',
        'ecr:InitiateLayerUpload', 'ecr:UploadLayerPart', 'ecr:CompleteLayerUpload', 'ecr:PutImage'] },
    { Sid: 'StackRead', Effect: 'Allow', Action: ['cloudformation:DescribeStacks', 'cloudformation:GetTemplate'],
      Resource: DEPLOY.readStacks.map(stack) },
    // The task definition a dormant step registered, which the migration starter then runs.
    { Sid: 'ApiTaskResourceRead', Effect: 'Allow', Action: 'cloudformation:DescribeStackResource', Resource: stack(DEPLOY.apiStack) },
    { Sid: 'ApiChangeSetRead', Effect: 'Allow', Action: 'cloudformation:DescribeChangeSet', Resource: apiStack },
    { Sid: 'ApiChangeSetDelete', Effect: 'Allow', Action: 'cloudformation:DeleteChangeSet', Resource: apiStack,
      Condition: { StringLike: { 'cloudformation:ChangeSetName': changeSets } } },
    { Sid: 'ApiChangeSetCreate', Effect: 'Allow', Action: 'cloudformation:CreateChangeSet', Resource: stack(DEPLOY.apiStack),
      Condition: {
        StringLike: { 'cloudformation:ChangeSetName': changeSets },
        StringEquals: { 'cloudformation:RoleArn': `arn:aws:iam::${account}:role/${DEPLOY.hostedExecutionRole}` },
        Null: { 'cloudformation:TemplateUrl': 'true' },
      } },
    { Sid: 'ApiChangeSetExecute', Effect: 'Allow', Action: 'cloudformation:ExecuteChangeSet', Resource: apiStack,
      Condition: { StringLike: { 'cloudformation:ChangeSetName': changeSets } } },
    { Sid: 'PassHostedExecutionRole', Effect: 'Allow', Action: 'iam:PassRole',
      Resource: `arn:aws:iam::${account}:role/${DEPLOY.hostedExecutionRole}`,
      Condition: { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } } },
    { Sid: 'ApiServiceRead', Effect: 'Allow', Action: 'ecs:DescribeServices',
      Resource: `arn:aws:ecs:${region}:${account}:service/${DEPLOY.cluster}/${DEPLOY.service}` },
    { Sid: 'ApiTaskDefinitionRead', Effect: 'Allow', Action: 'ecs:DescribeTaskDefinition', Resource: '*', Condition: inRegion },
    { Sid: 'ExistingWebApp', Effect: 'Allow', Action: ['amplifygen3:GetApp', 'amplifygen3:ListEnvironments'], Resource: app, Condition: inRegion },
    { Sid: 'ProductionWeb', Effect: 'Allow', Resource: environment, Condition: inRegion,
      Action: ['amplifygen3:GetEnvironment', 'amplifygen3:ListAliases', 'amplifygen3:CreateDeployment', 'amplifygen3:ListDeploymentsForEnvironment'] },
    { Sid: 'WebDeploymentRead', Effect: 'Allow', Action: 'amplifygen3:GetDeployment', Resource: `${environment}/deployment/*`, Condition: inRegion },
    { Sid: 'WebRollback', Effect: 'Allow', Action: 'amplifygen3:UpdateAliasRouting', Resource: `${environment}/alias/production`, Condition: inRegion },
    // P6-002 part 2: ask the migration starter, watch it, read the task's one result line and
    // check the processing queue is empty. The role cannot run tasks or pass task roles.
    { Sid: 'StartMigration', Effect: 'Allow', Action: 'states:StartExecution',
      Resource: `arn:aws:states:${region}:${account}:stateMachine:${DEPLOY.migrationStarter}` },
    { Sid: 'WatchMigration', Effect: 'Allow', Action: 'states:DescribeExecution',
      Resource: `arn:aws:states:${region}:${account}:execution:${DEPLOY.migrationStarter}:*` },
    { Sid: 'MigrationResult', Effect: 'Allow', Action: 'logs:GetLogEvents',
      Resource: `arn:aws:logs:${region}:${account}:log-group:${DEPLOY.runtimeLogGroup}:log-stream:runtime/api/*` },
    { Sid: 'ProcessingQuiet', Effect: 'Allow', Action: 'sqs:GetQueueAttributes',
      Resource: `arn:aws:sqs:${region}:${account}:${DEPLOY.processingQueue}` },
    { Sid: 'WebSourceTransfer', Effect: 'Allow', Action: ['amplifygen3:CreateSourceUpload', 'amplifygen3:GetSourceUpload'], Resource: '*', Condition: inRegion },
    // P6-002 worker deploys: upload the sealed ZIP as p6-002-worker/<sha256>.zip (never over an
    // existing object: writes must carry If-None-Match: *), then one Processing change set that moves only
    // WorkerPackageKey with the worker execution role, and read the two functions back.
    { Sid: 'WorkerPackageRead', Effect: 'Allow', Action: 's3:GetObject', Resource: workerPackages },
    { Sid: 'WorkerPackageUpload', Effect: 'Allow', Action: 's3:PutObject', Resource: workerPackages,
      Condition: { StringEquals: { 's3:if-none-match': '*' } } },
    { Sid: 'WorkerChangeSetRead', Effect: 'Allow', Action: 'cloudformation:DescribeChangeSet', Resource: workerStack },
    { Sid: 'WorkerChangeSetDelete', Effect: 'Allow', Action: 'cloudformation:DeleteChangeSet', Resource: workerStack,
      Condition: { StringLike: { 'cloudformation:ChangeSetName': workerChangeSet } } },
    { Sid: 'WorkerChangeSetCreate', Effect: 'Allow', Action: 'cloudformation:CreateChangeSet', Resource: stack(DEPLOY.workerStack),
      Condition: {
        StringLike: { 'cloudformation:ChangeSetName': workerChangeSet },
        StringEquals: { 'cloudformation:RoleArn': workerExecution },
        Null: { 'cloudformation:TemplateUrl': 'true' },
      } },
    { Sid: 'WorkerChangeSetExecute', Effect: 'Allow', Action: 'cloudformation:ExecuteChangeSet', Resource: workerStack,
      Condition: { StringLike: { 'cloudformation:ChangeSetName': workerChangeSet } } },
    { Sid: 'PassWorkerExecutionRole', Effect: 'Allow', Action: 'iam:PassRole', Resource: workerExecution,
      Condition: { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } } },
    { Sid: 'WorkerFunctionRead', Effect: 'Allow', Action: 'lambda:GetFunctionConfiguration',
      Resource: DEPLOY.workerFunctions.map(f => `arn:aws:lambda:${region}:${account}:function:${f}`) },
    // A change set may only update; never import resources into the stack.
    { Sid: 'NoResourceImport', Effect: 'Deny', Action: 'cloudformation:CreateChangeSet', Resource: '*',
      Condition: { Null: { 'cloudformation:ImportResourceTypes': 'false' } } },
    { Sid: 'NoUnrelatedMutation', Effect: 'Deny', Resource: '*',
      Action: ['amplifygen3:CreateApp', 'amplifygen3:CreateEnvironment', 'amplifygen3:DeleteBackendFromApp', 'amplifygen3:UpdateApp',
        'amplifygen3:UpdateEnvironment', 'amplifygen3:PutEnvironmentVariables', 'amplifygen3:DeleteEnvironmentVariables',
        'amplifygen3:ListEnvironmentVariables', 'ecr:BatchDeleteImage', 'ecr:PutImageTagMutability', 'ecr:SetRepositoryPolicy',
        'ecr:DeleteRepository', 'cloudformation:DeleteStack', 'cloudformation:UpdateStack', 'cloudformation:CreateStack',
        'ecs:RunTask', 'ecs:StartTask', 'ecs:RegisterTaskDefinition', 'ecs:ExecuteCommand',
        'states:CreateStateMachine', 'states:UpdateStateMachine', 'states:DeleteStateMachine',
        // The worker moves only through its change set, never by direct Lambda or S3 calls.
        'lambda:UpdateFunctionCode', 'lambda:UpdateFunctionConfiguration', 'lambda:InvokeFunction', 's3:DeleteObject',
        's3:PutObjectAcl', 's3:PutBucketPolicy'] },
  ];
}
