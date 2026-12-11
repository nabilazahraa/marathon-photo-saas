import { CfnCondition, CfnParameter, CfnRule, Fn, Aws, Stack, StackProps, Tags, aws_iam as iam } from 'aws-cdk-lib';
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
  readStacks: ['MarathonPhotoDevSecurityFoundation', 'MarathonPhotoDevApplication', 'MarathonPhotoDevHostedRuntime'],
  apiStack: 'MarathonPhotoDevHostedRuntime',
  changeSetPrefixes: ['deploy-api-', 'deploy-rollback-'],
  webApp: 'marathon-photo-dev-web',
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
  }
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
  return [
    { Sid: 'ApiImagePublish', Effect: 'Allow', Resource: `arn:aws:ecr:${region}:${account}:repository/${DEPLOY.ecrRepository}`,
      Action: ['ecr:DescribeRepositories', 'ecr:DescribeImages', 'ecr:BatchGetImage', 'ecr:BatchCheckLayerAvailability',
        'ecr:InitiateLayerUpload', 'ecr:UploadLayerPart', 'ecr:CompleteLayerUpload', 'ecr:PutImage'] },
    { Sid: 'StackRead', Effect: 'Allow', Action: ['cloudformation:DescribeStacks', 'cloudformation:GetTemplate'],
      Resource: DEPLOY.readStacks.map(stack) },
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
    { Sid: 'WebSourceTransfer', Effect: 'Allow', Action: ['amplifygen3:CreateSourceUpload', 'amplifygen3:GetSourceUpload'], Resource: '*', Condition: inRegion },
    // A change set may only update; never import resources into the stack.
    { Sid: 'NoResourceImport', Effect: 'Deny', Action: 'cloudformation:CreateChangeSet', Resource: '*',
      Condition: { Null: { 'cloudformation:ImportResourceTypes': 'false' } } },
    { Sid: 'NoUnrelatedMutation', Effect: 'Deny', Resource: '*',
      Action: ['amplifygen3:CreateApp', 'amplifygen3:CreateEnvironment', 'amplifygen3:DeleteBackendFromApp', 'amplifygen3:UpdateApp',
        'amplifygen3:UpdateEnvironment', 'amplifygen3:PutEnvironmentVariables', 'amplifygen3:DeleteEnvironmentVariables',
        'amplifygen3:ListEnvironmentVariables', 'ecr:BatchDeleteImage', 'ecr:PutImageTagMutability', 'ecr:SetRepositoryPolicy',
        'ecr:DeleteRepository', 'cloudformation:DeleteStack', 'cloudformation:UpdateStack', 'cloudformation:CreateStack'] },
  ];
}
