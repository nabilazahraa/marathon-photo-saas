import { Aws, CfnCondition, CfnOutput, CfnParameter, CfnResource, CfnRule, Fn, RemovalPolicy, Stack, Tags,
  aws_dynamodb as dynamodb, aws_iam as iam, aws_kms as kms } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { RestrictedDevelopmentSynthesizer } from './stack-contracts';

/** Ephemeral SSR identity state only; PostgreSQL remains the application database. */
export class HostedWebSessionsStack extends Stack {
  constructor(scope: Construct, options: { gen3?: boolean } = {}) {
    super(scope, 'MarathonPhotoDevHostedWebSessions', { env: { region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    Tags.of(this).add('project', 'marathon-photo'); Tags.of(this).add('env', 'dev');
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    const app = options.gen3 ? undefined : new CfnParameter(this, 'AmplifyAppId', { type: 'String', allowedPattern: 'd[a-z0-9]{1,19}' });
    // Gen3 is a reviewed development release candidate. Actual AWS operations
    // still require exact-head CI/owner release and each staged approval.
    new CfnRule(this, options.gen3 ? 'DevelopmentDeploymentOnly' : 'LocalOnly', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved account' },
      options.gen3
        ? { assert: Fn.conditionEquals(Aws.REGION, 'us-east-1'), assertDescription: 'Development frontend is restricted to us-east-1' }
        : { assert: Fn.conditionEquals('LOCAL_ONLY', 'RELEASED'), assertDescription: 'Independent security review and exact-head owner release required' },
    ] });
    const tableName = 'marathon-photo-dev-web-auth';
    const table = new dynamodb.CfnTable(this, 'Sessions', {
      tableName, billingMode: 'PAY_PER_REQUEST', keySchema: [{ attributeName: 'pk', keyType: 'HASH' }],
      attributeDefinitions: [{ attributeName: 'pk', attributeType: 'S' }],
      timeToLiveSpecification: { attributeName: 'ttl', enabled: true },
      sseSpecification: { sseEnabled: true, sseType: 'KMS' }, deletionProtectionEnabled: true,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: false },
    });
    table.applyRemovalPolicy(RemovalPolicy.RETAIN);
    const key = new kms.Key(this, 'EnvelopeKey', {
      description: 'Envelope encryption of ephemeral Marathon Photo development SSR identity state',
      enableKeyRotation: true, removalPolicy: RemovalPolicy.RETAIN,
    });
    Tags.of(key).add('component', 'web-session');
    const statements = [
      new iam.PolicyStatement({ actions: ['dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:DeleteItem'],
        resources: [table.attrArn], conditions: { 'ForAllValues:StringLike': { 'dynamodb:LeadingKeys': ['session#*', 'pending#*'] },
          Null: { 'dynamodb:LeadingKeys': 'false' } } }),
      new iam.PolicyStatement({ actions: ['kms:GenerateDataKey', 'kms:Decrypt'], resources: [key.keyArn],
        conditions: { StringEquals: { 'kms:EncryptionContext:scope': tableName },
          'ForAllValues:StringEquals': { 'kms:EncryptionContextKeys': ['scope', 'record', 'expires'] },
          Null: { 'kms:EncryptionContext:record': 'false', 'kms:EncryptionContext:expires': 'false' } } }),
    ];
    if (options.gen3) {
      this.gen3(table, key, statements);
      return;
    }
    const boundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'Boundary', Fn.sub(
      'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/marathon-photo/dev/WebSessionBoundary'));
    const role = new iam.Role(this, 'ComputeRole', {
      roleName: 'MarathonPhotoDev-WebSession', path: '/marathon-photo/dev/', permissionsBoundary: boundary,
      assumedBy: new iam.ServicePrincipal('amplify.amazonaws.com', { conditions: {
        StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID },
        ArnEquals: { 'aws:SourceArn': this.formatArn({ service: 'amplify', resource: 'apps', resourceName: app!.valueAsString }) },
      } }),
      inlinePolicies: { EphemeralSessionsOnly: new iam.PolicyDocument({ statements }) },
    });
    for (const [name, value] of Object.entries({ SessionTableName: table.ref, SessionKeyArn: key.keyArn, SsrComputeRoleArn: role.roleArn }))
      new CfnOutput(this, name, { value });
  }

  private gen3(table: dynamodb.CfnTable, key: kms.Key, statements: iam.PolicyStatement[]): void {
    const appName = 'marathon-photo-dev-web';
    const secret = new CfnParameter(this, 'CognitoClientSecretArn', { type: 'String', allowedPattern:
      '^arn:aws:secretsmanager:us-east-1:[0-9]{12}:secret:marathon-photo/dev/cognito-web-client-[A-Za-z0-9]{6}$' });
    // Provision the empty app before its generated hostname is known. Gen3 does
    // not accept empty environment values; omit origin until the alias is bound.
    // Missing origin fails readCognitoConfig closed; source deploy requires it.
    const origin = new CfnParameter(this, 'HostedOrigin', { type: 'String', default: '', allowedPattern: '^$|^https://[a-z0-9][a-z0-9-]{0,62}\\.amplify\\.app$|^https://fotosho\\.co$' });
    const hasOrigin = new CfnCondition(this, 'HasHostedOrigin', { expression: Fn.conditionNot(Fn.conditionEquals(origin.valueAsString, '')) });
    const inputs = {
      MARATHON_WEB_ORIGIN: origin.valueAsString,
      // P6-012: the API's custom domain (an API Gateway regional domain mapped to the same stage).
      MARATHON_API_BASE_URL: new CfnParameter(this, 'ApiOrigin', { type: 'String', allowedPattern: '^https://[a-z0-9]{10}\\.execute-api\\.us-east-1\\.amazonaws\\.com$|^https://api\\.fotosho\\.co$' }).valueAsString,
      MARATHON_COGNITO_ISSUER: new CfnParameter(this, 'CognitoIssuer', { type: 'String', allowedPattern: '^https://cognito-idp\\.us-east-1\\.amazonaws\\.com/us-east-1_[A-Za-z0-9]+$' }).valueAsString,
      MARATHON_COGNITO_CLIENT_ID: new CfnParameter(this, 'CognitoClientId', { type: 'String', allowedPattern: '[a-z0-9]+' }).valueAsString,
      MARATHON_COGNITO_DOMAIN: new CfnParameter(this, 'CognitoDomain', { type: 'String', allowedPattern: '^https://[a-z0-9-]+\\.auth\\.us-east-1\\.amazoncognito\\.com$' }).valueAsString,
      MARATHON_ENVIRONMENT: 'development', MARATHON_WEB_SESSION_STORE: 'dynamodb',
      MARATHON_WEB_SESSION_TABLE: table.ref, MARATHON_WEB_SESSION_KEY_ARN: key.keyArn,
      MARATHON_COGNITO_CLIENT_SECRET_ARN: secret.valueAsString,
    };
    statements.push(new iam.PolicyStatement({ actions: ['secretsmanager:GetSecretValue'], resources: [secret.valueAsString],
      conditions: { StringEquals: { 'secretsmanager:VersionStage': 'AWSCURRENT', 'aws:ResourceAccount': Aws.ACCOUNT_ID } } }));
    const logArn = Fn.sub(`arn:\${AWS::Partition}:logs:us-east-1:\${AWS::AccountId}:log-group:/aws/amplifygen3/${appName}/production/*`);
    statements.push(new iam.PolicyStatement({ actions: ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'], resources: [logArn] }));
    statements.push(new iam.PolicyStatement({ actions: ['amplifygen3:ResetCache', 'amplifygen3:StartCacheRevalidation'],
      resources: [Fn.sub(`arn:\${AWS::Partition}:amplifygen3:us-east-1:\${AWS::AccountId}:app/${appName}/environment/production/deployment/*`)] }));
    // Installed by the separate security operator, never editable by this CFN role.
    const boundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'Gen3Boundary', Fn.sub(
      'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/marathon-photo/dev/Gen3WebBoundary'));
    const trust = (environment: string) => new iam.ServicePrincipal('amplifygen3.amazonaws.com', { conditions: {
      StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID },
      ArnEquals: { 'aws:SourceArn': Fn.sub(`arn:\${AWS::Partition}:amplifygen3:us-east-1:\${AWS::AccountId}:app/${appName}/environment/${environment}`) },
    } });
    const role = new iam.Role(this, 'Gen3ProductionRole', { roleName: 'MarathonPhotoDev-Gen3Web', path: '/marathon-photo/dev/',
      assumedBy: trust('production'), permissionsBoundary: boundary,
      inlinePolicies: { HostedFrontendOnly: new iam.PolicyDocument({ statements }) } });
    const deny = [new iam.PolicyStatement({ effect: iam.Effect.DENY, actions: ['*'], resources: ['*'] })];
    const previewBoundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'Gen3PreviewBoundary', Fn.sub(
      'arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/marathon-photo/dev/Gen3PreviewBoundary'));
    const preview = new iam.Role(this, 'Gen3PreviewRole', { roleName: 'MarathonPhotoDev-Gen3Preview', path: '/marathon-photo/dev/',
      assumedBy: trust('preview'), permissionsBoundary: previewBoundary,
      inlinePolicies: { NoPreviewAccess: new iam.PolicyDocument({ statements: deny }) } });
    const web = { AccessLogConfig: { CloudWatchLogsConfig: { Status: 'DISABLED', SamplingRate: 0 }, S3Config: { Status: 'DISABLED', SamplingRate: 0 } } };
    const app = new CfnResource(this, 'Gen3App', { type: 'AWS::AmplifyGen3::App', properties: {
      AppName: appName,
      // Omit Backend entirely: {} would provision a replacement backend.
      Web: { BuildConfig: { InstallCommand: 'npm ci --ignore-scripts', BuildCommand: 'npm run build:gen3', OutputDirectory: '.amplify' } },
      ProductionEnvironment: { EnvironmentRoleArn: role.roleArn, EnvironmentRolePermissionMode: 'FULL', Web: web,
        WafLogConfigs: [web.AccessLogConfig],
        EnvironmentVariables: Object.entries(inputs).map(([Key, Value]) => {
          const entry = { Key, Value, Type: 'PLAINTEXT', Scope: 'ALL' };
          return Key === 'MARATHON_WEB_ORIGIN' ? Fn.conditionIf(hasOrigin.logicalId, entry, Aws.NO_VALUE) : entry;
        }) },
      PreviewEnvironment: { EnvironmentRoleArn: preview.roleArn, EnvironmentRolePermissionMode: 'SCOPED', Web: web, WafLogConfigs: [web.AccessLogConfig] },
      Tags: [{ Key: 'project', Value: 'marathon-photo' }, { Key: 'env', Value: 'dev' }],
      // No repository source configuration or automatic/preview deployments.
    } });
    app.applyRemovalPolicy(RemovalPolicy.RETAIN);
    for (const [name, value] of Object.entries({ SessionTableName: table.ref, SessionKeyArn: key.keyArn,
      SsrComputeRoleArn: role.roleArn, Gen3AppArn: app.ref })) new CfnOutput(this, name, { value });
  }
}
