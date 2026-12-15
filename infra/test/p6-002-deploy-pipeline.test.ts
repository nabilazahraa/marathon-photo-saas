import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DEPLOY, DeployPipelineStack } from '../lib/deploy-pipeline-stack';

const app = new App();
const stack = new DeployPipelineStack(app);
const template = Template.fromStack(stack).toJSON();
const resources = (type: string): any[] => Object.values(template.Resources).filter((r: any) => r.Type === type);
const list = (value: any): any[] => Array.isArray(value) ? value : [value];
const role = resources('AWS::IAM::Role').find(r => r.Properties.RoleName === 'MarathonPhotoDev-GitHubDeploy');
const statements: any[] = role.Properties.Policies.flatMap((p: any) => p.PolicyDocument.Statement);
const allows = statements.filter(s => s.Effect === 'Allow');

test('one independent stack: the GitHub OIDC provider (optional), the deploy role, the migration starter and the worker execution role, nothing else', () => {
  assert.deepEqual(app.synth().stacks.map(s => s.stackName), ['MarathonPhotoDevDeployPipeline']);
  assert.deepEqual(Object.values(template.Resources).map((r: any) => r.Type).sort(),
    ['AWS::IAM::OIDCProvider', 'AWS::IAM::Role', 'AWS::IAM::Role', 'AWS::IAM::Role', 'AWS::StepFunctions::StateMachine']);
  assert.equal(resources('AWS::IAM::OIDCProvider')[0].Condition, 'CreateGitHubOidcProvider');
  assert.deepEqual(resources('AWS::IAM::OIDCProvider')[0].Properties.ClientIdList, ['sts.amazonaws.com']);
  assert.doesNotMatch(JSON.stringify(template), /Fn::ImportValue|Custom::|AWS::Lambda/);
  assert.ok(template.Rules.ApprovedDevelopmentTarget);
});

test('reject unapproved stack identity, region and synthesizer overrides', () => {
  assert.throws(() => new DeployPipelineStack(new App(), 'Other'), /fixed/);
  assert.throws(() => new DeployPipelineStack(new App(), undefined, { env: { region: 'eu-west-1' } }), /fixed/);
  assert.throws(() => new DeployPipelineStack(new App(), undefined, { stackName: 'Other' }), /fixed/);
});

test('only a job in the protected hosted-dev environment of this repository can assume the role', () => {
  assert.equal(role.Properties.RoleName, 'MarathonPhotoDev-GitHubDeploy');
  assert.equal(role.Properties.MaxSessionDuration, 7200);
  const trust = role.Properties.AssumeRolePolicyDocument.Statement;
  assert.equal(trust.length, 1);
  assert.equal(trust[0].Action, 'sts:AssumeRoleWithWebIdentity');
  assert.deepEqual(trust[0].Condition, { StringEquals: {
    'token.actions.githubusercontent.com:aud': 'sts.amazonaws.com',
    'token.actions.githubusercontent.com:sub': 'repo:nabilazahraa@78802762/marathon-photo-saas@1461280462:environment:hosted-dev',
  } });
  assert.ok(trust[0].Principal.Federated['Fn::If']);
});

test('permissions are exactly the deploy tool needs: no wildcard actions, mutations scoped to named resources', () => {
  for (const s of allows) for (const a of list(s.Action)) assert.doesNotMatch(a, /\*/);
  const wildcard = allows.filter(s => list(s.Resource).includes('*')).flatMap(s => list(s.Action)).sort();
  assert.deepEqual(wildcard, ['amplifygen3:CreateSourceUpload', 'amplifygen3:GetSourceUpload', 'ecs:DescribeTaskDefinition']);
  const actions = allows.flatMap(s => list(s.Action));
  // S3 and Lambda only for the worker package and readback (their own test below).
  const worker = new Set(['WorkerPackageRead', 'WorkerPackageUpload', 'WorkerFunctionRead']);
  const other = allows.filter(s => !worker.has(s.Sid)).flatMap(s => list(s.Action));
  assert.ok(!other.some(a => /^(s3|lambda):/.test(a)));
  for (const forbidden of [/^iam:(?!PassRole$)/, /^cloudformation:(UpdateStack|CreateStack|DeleteStack)$/, /^ecs:(Update|Run|Register)/,
    /^rds:/, /^s3:(?!(GetObject|PutObject)$)/, /^secretsmanager:/, /^ssm:/, /^lambda:(?!GetFunctionConfiguration$)/, /^ses:/,
    /EnvironmentVariables$/, /^ecr:BatchDeleteImage$/,
    /^ecs:(StartTask|StopTask|ExecuteCommand)$/, /^states:(Create|Update|Delete|StopExecution)/, /^events:/, /^logs:(?!GetLogEvents$)/]) {
    assert.ok(!actions.some(a => forbidden.test(a)), String(forbidden));
  }
  const create = allows.find(s => s.Sid === 'ApiChangeSetCreate');
  assert.deepEqual(create.Resource, 'arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevHostedRuntime/*');
  assert.deepEqual(create.Condition.StringLike['cloudformation:ChangeSetName'], ['deploy-api-*', 'deploy-rollback-*']);
  assert.equal(create.Condition.StringEquals['cloudformation:RoleArn'],
    'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-HostedExecution');
  const execute = allows.find(s => s.Sid === 'ApiChangeSetExecute');
  assert.deepEqual(execute.Condition.StringLike['cloudformation:ChangeSetName'], ['deploy-api-*', 'deploy-rollback-*']);
  assert.deepEqual(allows.filter(s => list(s.Action).includes('iam:PassRole')).map(s => s.Resource),
    ['arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-HostedExecution',
      'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-WorkerDeployExecution']);
  const pass = allows.find(s => s.Sid === 'PassHostedExecutionRole');
  assert.deepEqual(pass.Condition, { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } });
  assert.equal(allows.find(s => s.Sid === 'WebRollback').Resource,
    'arn:aws:amplifygen3:us-east-1:089296488629:app/marathon-photo-dev-web/environment/production/alias/production');
  assert.equal(allows.find(s => s.Sid === 'ApiImagePublish').Resource,
    'arn:aws:ecr:us-east-1:089296488629:repository/marathon-photo-dev-api');
  const importDeny = statements.find(s => s.Sid === 'NoResourceImport');
  assert.deepEqual(importDeny.Condition, { Null: { 'cloudformation:ImportResourceTypes': 'false' } });
  assert.deepEqual(execute.Resource, ['arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevHostedRuntime/*',
    'arn:aws:cloudformation:us-east-1:089296488629:changeSet/deploy-api-*/*',
    'arn:aws:cloudformation:us-east-1:089296488629:changeSet/deploy-rollback-*/*']);
  assert.equal(template.Parameters.DeploymentApprovalReference.AllowedPattern.includes('#'), false);
  const deny = statements.find(s => s.Sid === 'NoUnrelatedMutation');
  for (const a of ['amplifygen3:ListEnvironmentVariables', 'amplifygen3:PutEnvironmentVariables', 'ecr:BatchDeleteImage', 'cloudformation:UpdateStack']) {
    assert.ok(list(deny.Action).includes(a), a);
  }
  assert.equal(DEPLOY.environment, 'hosted-dev');
});

test('the deploy role may only ask the migration starter, watch it and read its result', () => {
  const by = (sid: string) => allows.find(s => s.Sid === sid);
  assert.deepEqual([by('StartMigration').Action, by('StartMigration').Resource],
    ['states:StartExecution', 'arn:aws:states:us-east-1:089296488629:stateMachine:MarathonPhotoDev-MigrationStarter']);
  assert.deepEqual([by('WatchMigration').Action, by('WatchMigration').Resource],
    ['states:DescribeExecution', 'arn:aws:states:us-east-1:089296488629:execution:MarathonPhotoDev-MigrationStarter:*']);
  assert.equal(by('MigrationResult').Resource,
    'arn:aws:logs:us-east-1:089296488629:log-group:MarathonPhotoDev-HostedRuntime-v1:log-stream:runtime/api/*');
  assert.deepEqual([by('ProcessingQuiet').Action, by('ProcessingQuiet').Resource],
    ['sqs:GetQueueAttributes', 'arn:aws:sqs:us-east-1:089296488629:marathon-photo-dev-processing']);
  const deny = statements.find(s => s.Sid === 'NoUnrelatedMutation');
  for (const a of ['ecs:RunTask', 'ecs:StartTask', 'ecs:RegisterTaskDefinition', 'ecs:ExecuteCommand',
    'states:CreateStateMachine', 'states:UpdateStateMachine', 'states:DeleteStateMachine']) assert.ok(list(deny.Action).includes(a), a);
});

test('the migration starter runs one API-family task with a fixed command, network and the Initializer role', () => {
  const machine = resources('AWS::StepFunctions::StateMachine')[0];
  assert.equal(machine.Properties.StateMachineName, 'MarathonPhotoDev-MigrationStarter');
  assert.equal(machine.Properties.StateMachineType, 'STANDARD');
  const definition = JSON.parse(machine.Properties.DefinitionString);
  assert.deepEqual(Object.keys(definition.States).sort(), ['CheckInput', 'Migrate', 'RefuseInput']);
  assert.deepEqual(definition.States.CheckInput.Choices, [{ Variable: '$.taskDefinition',
    StringMatches: 'arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:*', Next: 'Migrate' }]);
  const run = definition.States.Migrate;
  assert.equal(run.Resource, 'arn:aws:states:::ecs:runTask.sync');
  assert.equal(run.TimeoutSeconds, 1200);
  // Only fields the Step Functions ECS integration accepts (StartedBy is refused at create).
  assert.deepEqual(Object.keys(run.Parameters).sort(), [
    'Cluster', 'EnableExecuteCommand', 'LaunchType', 'NetworkConfiguration', 'Overrides', 'PlatformVersion', 'TaskDefinition.$',
  ]);
  // Only the task definition comes from the input; everything else is fixed here.
  const dynamic = Object.keys(run.Parameters).filter(k => k.endsWith('.$'));
  assert.deepEqual(dynamic, ['TaskDefinition.$']);
  assert.equal(run.Parameters['TaskDefinition.$'], '$.taskDefinition');
  assert.equal(JSON.stringify(run.Parameters.Overrides).includes('.$'), false);
  assert.deepEqual(run.Parameters.Overrides, {
    TaskRoleArn: 'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-Initializer',
    ContainerOverrides: [{ Name: 'api', Command: ['/app/.venv/bin/python', '/app/operators/pipeline_migration_task.py'] }],
  });
  assert.equal(run.Parameters.Cluster, 'arn:aws:ecs:us-east-1:089296488629:cluster/marathon-photo-dev');
  assert.equal(run.Parameters.EnableExecuteCommand, false);
  assert.equal(run.Parameters.NetworkConfiguration.AwsvpcConfiguration.AssignPublicIp, 'DISABLED');

  const starter = resources('AWS::IAM::Role').find(r => r.Properties.RoleName === 'MarathonPhotoDev-MigrationStarter');
  const trust = starter.Properties.AssumeRolePolicyDocument.Statement;
  assert.equal(trust.length, 1);
  assert.deepEqual(trust[0].Principal, { Service: 'states.amazonaws.com' });
  assert.equal(trust[0].Condition.ArnLike['aws:SourceArn'],
    'arn:aws:states:us-east-1:089296488629:stateMachine:MarathonPhotoDev-MigrationStarter');
  const own: any[] = starter.Properties.Policies.flatMap((p: any) => p.PolicyDocument.Statement);
  assert.ok(own.every(s => s.Effect === 'Allow'));
  assert.deepEqual(own.flatMap(s => list(s.Action)).sort(), ['ecs:DescribeTasks', 'ecs:RunTask', 'ecs:StopTask',
    'events:DescribeRule', 'events:PutRule', 'events:PutTargets', 'iam:PassRole']);
  const by = (sid: string) => own.find(s => s.Sid === sid);
  assert.equal(by('RunMigrationTask').Resource, 'arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:*');
  assert.deepEqual(by('RunMigrationTask').Condition, { ArnEquals: { 'ecs:cluster': 'arn:aws:ecs:us-east-1:089296488629:cluster/marathon-photo-dev' } });
  assert.deepEqual(by('PassTaskRoles').Resource, ['arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-Initializer',
    'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-TaskExecution']);
  assert.deepEqual(by('PassTaskRoles').Condition, { StringEquals: { 'iam:PassedToService': 'ecs-tasks.amazonaws.com' } });
  assert.equal(by('SyncTaskEvents').Resource, 'arn:aws:events:us-east-1:089296488629:rule/StepFunctionsGetEventsForECSTaskRule');
});

test('the deploy role moves the worker only by a deploy-worker change set run by the worker execution role', () => {
  const by = (sid: string) => allows.find(s => s.Sid === sid);
  const processing = 'arn:aws:cloudformation:us-east-1:089296488629:stack/MarathonPhotoDevProcessing/*';
  const execution = 'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-WorkerDeployExecution';
  const create = by('WorkerChangeSetCreate');
  assert.equal(create.Resource, processing);
  assert.deepEqual(create.Condition, { StringLike: { 'cloudformation:ChangeSetName': 'deploy-worker-*' },
    StringEquals: { 'cloudformation:RoleArn': execution }, Null: { 'cloudformation:TemplateUrl': 'true' } });
  for (const sid of ['WorkerChangeSetExecute', 'WorkerChangeSetDelete', 'WorkerChangeSetRead']) {
    assert.deepEqual(by(sid).Resource, [processing, 'arn:aws:cloudformation:us-east-1:089296488629:changeSet/deploy-worker-*/*']);
  }
  assert.deepEqual(by('WorkerChangeSetExecute').Condition, { StringLike: { 'cloudformation:ChangeSetName': 'deploy-worker-*' } });
  assert.deepEqual(by('PassWorkerExecutionRole').Condition, { StringEquals: { 'iam:PassedToService': 'cloudformation.amazonaws.com' } });
  // The package: only under p6-002-worker/ in the CDK assets bucket (never where CDK puts other
  // stacks' assets), and a write only with If-None-Match: *.
  const packages = 'arn:aws:s3:::cdk-hnb659fds-assets-089296488629-us-east-1/p6-002-worker/*';
  assert.deepEqual([by('WorkerPackageUpload').Action, by('WorkerPackageUpload').Resource], ['s3:PutObject', packages]);
  assert.deepEqual(by('WorkerPackageUpload').Condition, { StringEquals: { 's3:if-none-match': '*' } });
  assert.deepEqual([by('WorkerPackageRead').Action, by('WorkerPackageRead').Resource], ['s3:GetObject', packages]);
  assert.deepEqual(by('WorkerFunctionRead').Resource, ['arn:aws:lambda:us-east-1:089296488629:function:marathon-photo-dev-worker',
    'arn:aws:lambda:us-east-1:089296488629:function:marathon-photo-dev-upload-cleanup']);
  const deny = statements.find(s => s.Sid === 'NoUnrelatedMutation');
  for (const a of ['lambda:UpdateFunctionCode', 'lambda:UpdateFunctionConfiguration', 'lambda:InvokeFunction', 's3:DeleteObject',
    'cloudformation:UpdateStack']) assert.ok(list(deny.Action).includes(a), a);
});

test('the worker execution role can only update the two worker functions and read what their update needs', () => {
  const execution = resources('AWS::IAM::Role').find(r => r.Properties.RoleName === 'MarathonPhotoDev-WorkerDeployExecution');
  assert.equal(execution.Properties.Path, '/marathon-photo/dev/');
  const trust = execution.Properties.AssumeRolePolicyDocument.Statement;
  assert.equal(trust.length, 1);
  assert.deepEqual(trust[0].Principal, { Service: 'cloudformation.amazonaws.com' });
  const own: any[] = execution.Properties.Policies.flatMap((p: any) => p.PolicyDocument.Statement);
  assert.ok(own.every(s => s.Effect === 'Allow'));
  const actions = own.flatMap(s => list(s.Action));
  for (const a of actions) assert.doesNotMatch(a, /\*/);
  const roleReads = ['iam:GetRole', 'iam:GetRolePolicy', 'iam:ListAttachedRolePolicies', 'iam:ListRolePolicies'];
  for (const forbidden of [/^iam:(?!PassRole$|GetRole$|GetRolePolicy$|ListAttachedRolePolicies$|ListRolePolicies$)/i, /^lambda:(Create|Delete|Invoke|Add|Remove|Publish|Put)/i, /^s3:(Put|Delete)/i,
    /^events:(Put|Remove|Delete|Tag|Untag)/i, /^cloudformation:/i, /^ec2:(?!Describe)/i, /^kms:/i]) {
    assert.ok(!actions.some(a => forbidden.test(a)), String(forbidden));
  }
  const by = (sid: string) => own.find(s => s.Sid === sid);
  assert.deepEqual(by('WorkerFunctionCode').Resource, ['arn:aws:lambda:us-east-1:089296488629:function:marathon-photo-dev-worker',
    'arn:aws:lambda:us-east-1:089296488629:function:marathon-photo-dev-upload-cleanup']);
  assert.equal(by('PassExistingWorkerRole').Resource, 'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-Worker');
  assert.deepEqual(by('PassExistingWorkerRole').Condition, { StringEquals: { 'iam:PassedToService': 'lambda.amazonaws.com' } });
  assert.equal(by('WorkerPackageRead').Resource, 'arn:aws:s3:::cdk-hnb659fds-assets-089296488629-us-east-1/p6-002-worker/*');
  // Only the worker role may be read (the template's WorkerRoleArn output), and nothing else in IAM.
  assert.deepEqual(by('WorkerRoleRead').Action, roleReads);
  assert.equal(by('WorkerRoleRead').Resource, 'arn:aws:iam::089296488629:role/marathon-photo/dev/MarathonPhotoDev-Worker');
  assert.deepEqual(own.filter(s => list(s.Action).some(a => roleReads.includes(a))).map(s => s.Sid), ['WorkerRoleRead']);
  // GetAtt of the worker log group is resolved with this role; the only logs action it has.
  const release = JSON.parse(readFileSync(resolve(__dirname, '../../operations/p6-002/worker-release/Processing.release.template.json'), 'utf8'));
  assert.equal(release.Resources.WorkerLogsC1193B08.Properties.LogGroupName, DEPLOY.workerLogGroup);
  assert.equal(by('WorkerLogGroupRead').Resource, 'arn:aws:logs:us-east-1:089296488629:log-group:*');
  assert.deepEqual(by('WorkerLogGroupTags').Resource, ['arn:aws:logs:us-east-1:089296488629:log-group:MarathonPhotoDev-WorkerLogs-v1',
    'arn:aws:logs:us-east-1:089296488629:log-group:MarathonPhotoDev-WorkerLogs-v1:*']);
  assert.deepEqual(actions.filter(a => a.toLowerCase().startsWith('logs:')), ['logs:DescribeLogGroups', 'logs:ListTagsForResource']);
  // CloudFormation resolves the template's SSM-typed BootstrapVersion parameter with this role.
  assert.equal(by('BootstrapVersionRead').Action, 'ssm:GetParameters');
  assert.equal(by('BootstrapVersionRead').Resource, 'arn:aws:ssm:us-east-1:089296488629:parameter/cdk-bootstrap/hnb659fds/version');
  assert.deepEqual(actions.filter(a => a.startsWith('ssm:')), ['ssm:GetParameters']);
  assert.deepEqual(own.filter(s => list(s.Resource).includes('*')).flatMap(s => list(s.Action)).sort(),
    ['ec2:DescribeSecurityGroups', 'ec2:DescribeSubnets', 'ec2:DescribeVpcs']);
});

test('the deploy tool binding (worker.json) names the same stack, role, bucket and functions', () => {
  const binding = JSON.parse(readFileSync(resolve(__dirname, '../../operations/p6-002/worker.json'), 'utf8'));
  assert.equal(binding.stackName, DEPLOY.workerStack);
  assert.match(binding.stackId, /^arn:aws:cloudformation:us-east-1:089296488629:stack\/MarathonPhotoDevProcessing\//);
  assert.equal(binding.executionRoleArn, `arn:aws:iam::089296488629:role/marathon-photo/dev/${DEPLOY.workerExecutionRole}`);
  assert.equal(binding.packageBucket, DEPLOY.workerPackageBucket);
  assert.equal(binding.packagePrefix, DEPLOY.workerPackagePrefix);
  // Every S3 resource either role names is under the prefix.
  const all = [...statements, ...resources('AWS::IAM::Role').flatMap(r => (r.Properties.Policies ?? [])
    .flatMap((p: any) => p.PolicyDocument.Statement))];
  for (const s of all) for (const r of list(s.Resource)) {
    if (typeof r === 'string' && r.startsWith('arn:aws:s3:::')) {
      assert.ok(r.startsWith(`arn:aws:s3:::${DEPLOY.workerPackageBucket}/${DEPLOY.workerPackagePrefix}`), r);
    }
  }
  assert.deepEqual(Object.values(binding.functions).sort(), [...DEPLOY.workerFunctions].sort());
});
