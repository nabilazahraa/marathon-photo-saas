import {
  ArnFormat, Aws, CfnCondition, CfnDeletionPolicy, CfnOutput, CfnParameter, CfnRule, Fn,
  RemovalPolicy, Stack, StackProps, Tags,
  aws_ec2 as ec2, aws_ecs as ecs, aws_ecr as ecr,
  aws_elasticloadbalancingv2 as elb, aws_iam as iam, aws_logs as logs,
  aws_secretsmanager as secretsmanager,
  aws_apigatewayv2 as gateway,
} from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { importValue, RestrictedDevelopmentSynthesizer } from './stack-contracts';
import { gen3Origin, LOCAL_DASHBOARD_ORIGIN, type HostingStage } from './runtime-origin';
import { PARTICIPANT_WEB_ORIGIN, PREVIOUS_API_TASK_PATTERN, PUBLIC_WEB_ORIGIN, SES_SETTINGS_KEY_ARN, SES_SETTINGS_KEYS, SES_SETTINGS_SECRET_ARN, STAFF_PROVISIONING_ENVIRONMENT } from './p6-001-release';

export interface HostedRuntimeProps extends StackProps {
  readonly frontendStage?: HostingStage;
  readonly additionalDashboardOrigin?: string;
  /** First release creates generated IDs before the operator pins child-resource IAM. */
  readonly gatewayPhase?: 'repository' | 'foundation' | 'complete';
  /**
   * P6-001 live configuration (p6-001-release.ts): Phase 4 activation switch and sealed image
   * digest, participant web origin, SES settings secret, payment test mode.
   */
  readonly liveRelease?: boolean;
}

/** Restricted synthetic-data Stage1 release; Stage2 remains deployment-prohibited. */
export class HostedRuntimeStack extends Stack {
  constructor(scope: Construct, id = 'MarathonPhotoDevHostedRuntime', props: HostedRuntimeProps = {}) {
    if (props.liveRelease && (props.frontendStage !== 'stage1' || (props.gatewayPhase ?? 'complete') !== 'complete'
      || props.additionalDashboardOrigin !== PARTICIPANT_WEB_ORIGIN)) {
      throw new Error('The P6-001 live configuration is stage1, complete, with the participant web origin');
    }
    super(scope, id, { ...props, env: { ...props.env, region: 'us-east-1' },
      synthesizer: new RestrictedDevelopmentSynthesizer() });
    Tags.of(this).add('project', 'marathon-photo');
    Tags.of(this).add('env', 'dev');
    const account = new CfnParameter(this, 'ApprovedDevAccount', { type: 'String', allowedPattern: '[0-9]{12}' });
    new CfnRule(this, 'ApprovedTarget', { assertions: [
      { assert: Fn.conditionEquals(Aws.ACCOUNT_ID, account.valueAsString), assertDescription: 'Exact approved development account' },
      { assert: Fn.conditionEquals(Aws.REGION, 'us-east-1'), assertDescription: 'Stage1 is restricted to us-east-1' },
      ...(props.frontendStage === 'stage2' ? [{ assert: Fn.conditionEquals('LOCAL_ONLY', 'RELEASED'),
        assertDescription: 'Stage2 requires a separate reviewed owner release' }] : []),
    ] });
    // First create only this retained repository. No task definition, secret,
    // image digest placeholder or running service is needed to publish an image.
    const repository = new ecr.Repository(this, 'ApiImage', {
      repositoryName: 'marathon-photo-dev-api', imageTagMutability: ecr.TagMutability.IMMUTABLE,
      imageScanOnPush: true, removalPolicy: RemovalPolicy.RETAIN, emptyOnDelete: false,
    });
    if (props.gatewayPhase === 'repository') {
      new CfnOutput(this, 'ImageRepository', { value: repository.repositoryUri });
      return;
    }
    const dashboard = new CfnParameter(this, 'DashboardOrigin', {
      type: 'String',
      ...(props.frontendStage === 'stage2'
        ? { allowedPattern: '^https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?$' }
        : { default: LOCAL_DASHBOARD_ORIGIN, allowedValues: [LOCAL_DASHBOARD_ORIGIN] }),
      description: 'One exact dashboard origin, also supplied as Storage.UploadOrigin. Stage1 is localhost:3000 only.',
    });
    const issuer = new CfnParameter(this, 'CognitoIssuer', {
      type: 'String', allowedPattern: '^https://cognito-idp\\.us-east-1\\.amazonaws\\.com/us-east-1_[A-Za-z0-9]+$',
    });
    const clientId = new CfnParameter(this, 'CognitoClientId', { type: 'String', allowedPattern: '[a-z0-9]+' });
    const digest = new CfnParameter(this, 'ApiImageDigest', { type: 'String', allowedPattern: 'sha256:[a-f0-9]{64}' });
    const approval = new CfnParameter(this, 'InitializationApprovalReference', { type: 'String', default: '' });
    const desired = new CfnParameter(this, 'ApiDesiredCount', { type: 'Number', default: 0,
      allowedValues: props.gatewayPhase === 'foundation' ? ['0'] : ['0', '1', '2'] });
    const bootstrapExact = new CfnParameter(this, 'BootstrapSecretArn', {
      type: 'String', noEcho: true,
      allowedPattern: '^arn:aws:secretsmanager:us-east-1:[0-9]{12}:secret:marathon-photo/dev/bootstrap-[A-Za-z0-9]{6}$',
    });
    const roleArn = (name: string) => this.formatArn({ service: 'iam', region: '', resource: 'role',
      resourceName: 'marathon-photo/dev/MarathonPhotoDev-' + name, arnFormat: ArnFormat.SLASH_RESOURCE_NAME });
    const boundary = (name: string) => iam.ManagedPolicy.fromManagedPolicyArn(this, name,
      this.formatArn({ service: 'iam', region: '', resource: 'policy',
        resourceName: 'marathon-photo/dev/' + name, arnFormat: ArnFormat.SLASH_RESOURCE_NAME }));
    const trust = new iam.ServicePrincipal('ecs-tasks.amazonaws.com', { conditions: {
      StringEquals: { 'aws:SourceAccount': Aws.ACCOUNT_ID },
      ArnLike: { 'aws:SourceArn': this.formatArn({ service: 'ecs', resource: '*', arnFormat: ArnFormat.NO_RESOURCE_NAME }) },
    } });
    const image = repository.repositoryUriForDigest(digest.valueAsString);
    const logGroup = new logs.LogGroup(this, 'ApiLogs', {
      logGroupName: 'MarathonPhotoDev-HostedRuntime-v1', retention: logs.RetentionDays.ONE_WEEK,
      removalPolicy: RemovalPolicy.RETAIN,
    });
    const execution = new iam.Role(this, 'TaskExecution', {
      roleName: 'MarathonPhotoDev-TaskExecution', path: '/marathon-photo/dev/',
      assumedBy: trust, permissionsBoundary: boundary('TaskExecutionBoundary'),
    });
    repository.grantPull(execution);
    logGroup.grantWrite(execution);
    const locator = new secretsmanager.Secret(this, 'LocatorKey', {
      secretName: 'marathon-photo/dev/locator', removalPolicy: RemovalPolicy.RETAIN,
      generateSecretString: { secretStringTemplate: '{}', generateStringKey: 'key', passwordLength: 48, excludePunctuation: true },
    });
    // Existing API role reads only scoped runtime secrets. No bootstrap secret or original GET.
    new iam.Policy(this, 'ApiLocatorRead', {
      statements: [new iam.PolicyStatement({ actions: ['secretsmanager:GetSecretValue'], resources: [locator.secretArn] })],
      roles: [iam.Role.fromRoleArn(this, 'ApiRole', roleArn('DemoApi'))],
    });
    const initializer = new iam.Role(this, 'Initializer', {
      roleName: 'MarathonPhotoDev-Initializer', path: '/marathon-photo/dev/',
      assumedBy: trust, permissionsBoundary: boundary('InitializerBoundary'),
    });
    const secretArns = Object.fromEntries(['app', 'identity', 'public', 'worker'].map(component => [
      component, importValue('Database', component[0]!.toUpperCase() + component.slice(1) + 'SecretArn'),
    ]));
    initializer.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue'], resources: [bootstrapExact.valueAsString, ...Object.values(secretArns)],
    }));
    initializer.addToPolicy(new iam.PolicyStatement({ actions: ['rds:DescribeDBInstances'], resources: [
      this.formatArn({ service: 'rds', resource: 'db', resourceName: 'marathonphotodev-database-v1', arnFormat: ArnFormat.COLON_RESOURCE_NAME }),
    ] }));
    const cluster = new ecs.CfnCluster(this, 'Cluster', { clusterName: 'marathon-photo-dev' });
    // P4-008: face search stays off until both are set by a recorded deployment decision.
    // The threshold has no default (measured false-positive rate; P4-003); empty omits it.
    const live = props.liveRelease === true;
    const faceProvider = new CfnParameter(this, 'FaceProvider', {
      type: 'String', default: 'disabled', allowedValues: ['disabled', 'rekognition'],
      ...(live ? { description: 'P4-008 face provider for the API. Searches also need a threshold.' } : {}),
    });
    const faceThreshold = new CfnParameter(this, 'FaceMatchThreshold', {
      type: 'String', default: '', allowedPattern: '^$|^(100(\\.0{1,2})?|[5-9][0-9](\\.[0-9]{1,2})?)$',
      description: live ? 'Recorded similarity threshold (50-100). Empty refuses searches.'
        : 'Measured similarity threshold, 50-100 with up to two decimals; empty refuses face search.',
    });
    // P6-001 live: the service keeps the previous revision until the migrated database is
    // confirmed (Phase4ActivateApi=true); the API image is the sealed release digest.
    // P6-010: kept so the pipeline's parameter set is unchanged; no longer read (PUBLIC_WEB_ORIGIN).
    if (live) new CfnParameter(this, 'ParticipantWebOrigin', {
      type: 'String', allowedValues: [PARTICIPANT_WEB_ORIGIN], description: 'Exact existing approved Gen3 origin; no additional origin',
    });
    const paymentTestMode = live ? new CfnParameter(this, 'PaymentTestMode', {
      type: 'String', default: 'false', allowedValues: ['false', 'true'],
      description: 'P5-002 free test-mode payment adapter; development stack only.',
    }) : undefined;
    const activate = live ? new CfnParameter(this, 'Phase4ActivateApi', {
      type: 'String', default: 'false', allowedValues: ['false', 'true'],
    }) : undefined;
    const releaseDigest = live ? new CfnParameter(this, 'Phase4ApiImageDigest', {
      type: 'String', allowedPattern: '^sha256:[a-f0-9]{64}$',
    }) : undefined;
    // P6-002 part 2: any revision of the API family, so the pipeline's dormant step can keep
    // the service on the revision it runs while a migration uses the new one.
    const previousTask = live ? new CfnParameter(this, 'Phase4PreviousApiTaskArn', {
      type: 'String', allowedPattern: PREVIOUS_API_TASK_PATTERN,
    }) : undefined;
    const databaseReady = live ? new CfnCondition(this, 'Phase4DatabaseReady', {
      expression: Fn.conditionEquals(activate!.valueAsString, 'true'),
    }) : undefined;
    if (live) {
      execution.addToPolicy(new iam.PolicyStatement({ actions: ['secretsmanager:GetSecretValue'], resources: [SES_SETTINGS_SECRET_ARN] }));
      execution.addToPolicy(new iam.PolicyStatement({ actions: ['kms:Decrypt'], resources: [SES_SETTINGS_KEY_ARN],
        conditions: { StringEquals: { 'kms:EncryptionContext:SecretARN': SES_SETTINGS_SECRET_ARN,
          'kms:ViaService': 'secretsmanager.us-east-1.amazonaws.com' } } }));
    }
    const hasFaceThreshold = new CfnCondition(this, 'HasFaceMatchThreshold', {
      expression: Fn.conditionNot(Fn.conditionEquals(faceThreshold.valueAsString, '')),
    });
    const environment = [
      ['MARATHON_ENVIRONMENT', 'development'], ['MARATHON_AWS_REGION', 'us-east-1'],
      ['AWS_DEFAULT_REGION', 'us-east-1'], ['MARATHON_DB_HOST', importValue('Database', 'EndpointAddress')],
      ['MARATHON_DB_SSLROOTCERT', '/app/certs/global-bundle.pem'],
      ['MARATHON_OBJECT_STORAGE_BACKEND', 's3'],
      ['MARATHON_ORIGINALS_BUCKET', importValue('Storage', 'OriginalsBucketName')],
      ['MARATHON_PREVIEWS_BUCKET', importValue('Storage', 'PreviewsBucketName')],
      ['MARATHON_WORKER_QUEUE_URL', importValue('Messaging', 'ProcessingQueueUrl')],
      ['MARATHON_UPLOAD_ROLE_ARN', roleArn('Upload')],
      // P5-007: entitled original downloads (unset: downloads answer 503).
      ...(live ? [['MARATHON_DOWNLOAD_ROLE_ARN', roleArn('Download')]] : []),
      // P6-010: the live API accepts only the product's public web address (p6-001-release.ts).
      ['MARATHON_ALLOWED_ORIGIN', live ? PUBLIC_WEB_ORIGIN : dashboard.valueAsString],
      ['MARATHON_COGNITO_ISSUER', issuer.valueAsString], ['MARATHON_COGNITO_CLIENT_ID', clientId.valueAsString],
      ['MARATHON_LOCATOR_SECRET_ARN', locator.secretArn], ['MARATHON_BIOMETRICS_ENABLED', 'false'],
      ...['app', 'identity', 'public'].map(component => ['MARATHON_' + component.toUpperCase() + '_SECRET_ARN', secretArns[component]!]),
      ['MARATHON_FACE_PROVIDER', faceProvider.valueAsString],
      // P6-009: staff invitations through the dashboard's Cognito pool (live release only).
      ...(live ? STAFF_PROVISIONING_ENVIRONMENT : []),
    ].map(([name, value]) => ({ name: name!, value: value! }));
    // Raw intrinsic: CDK does not rename keys inside Fn::If, so use CloudFormation's Name/Value.
    const apiEnvironment = [...environment, Fn.conditionIf(hasFaceThreshold.logicalId,
      { Name: 'MARATHON_FACE_MATCH_THRESHOLD', Value: faceThreshold.valueAsString }, Aws.NO_VALUE),
      ...(live ? [{ name: 'MARATHON_PAYMENT_TEST_MODE', value: paymentTestMode!.valueAsString }] : [])];
    const container = {
      name: 'api', image, essential: true, readonlyRootFilesystem: true, user: '10001',
      linuxParameters: { capabilities: { drop: ['ALL'] }, initProcessEnabled: true },
      logConfiguration: { logDriver: 'awslogs', options: {
        'awslogs-group': logGroup.logGroupName, 'awslogs-region': 'us-east-1', 'awslogs-stream-prefix': 'runtime',
      } },
    };
    const task = new ecs.CfnTaskDefinition(this, 'ApiTask', {
      family: 'marathon-photo-dev-api', cpu: '512', memory: '1024', networkMode: 'awsvpc',
      requiresCompatibilities: ['FARGATE'], runtimePlatform: { cpuArchitecture: 'ARM64', operatingSystemFamily: 'LINUX' },
      executionRoleArn: execution.roleArn, taskRoleArn: roleArn('DemoApi'),
      containerDefinitions: [{ ...container, environment: apiEnvironment, portMappings: [{ containerPort: 8000, protocol: 'tcp' }],
        ...(live ? {
          image: repository.repositoryUriForDigest(releaseDigest!.valueAsString),
          secrets: SES_SETTINGS_KEYS.map(key => ({ name: key, valueFrom: `${SES_SETTINGS_SECRET_ARN}:${key}::` })),
        } : {}) }],
    });
    // Each release registers a new revision; the previous one stays for rollback.
    if (live) task.cfnOptions.updateReplacePolicy = CfnDeletionPolicy.RETAIN;
    const initEnvironment = environment.filter(item => [
      'MARATHON_DB_HOST', 'MARATHON_DB_SSLROOTCERT', 'AWS_DEFAULT_REGION',
      'MARATHON_APP_SECRET_ARN', 'MARATHON_IDENTITY_SECRET_ARN', 'MARATHON_PUBLIC_SECRET_ARN',
    ].includes(item.name));
    const initialization = new ecs.CfnTaskDefinition(this, 'InitializationTask', {
      family: 'marathon-photo-dev-initialize', cpu: '512', memory: '1024', networkMode: 'awsvpc',
      requiresCompatibilities: ['FARGATE'], runtimePlatform: { cpuArchitecture: 'ARM64', operatingSystemFamily: 'LINUX' },
      executionRoleArn: execution.roleArn, taskRoleArn: initializer.roleArn,
      containerDefinitions: [{
        ...container, name: 'initialize', entryPoint: ['/app/.venv/bin/python'],
        command: ['-m', 'marathon_api.initialize_hosted', '--mode', 'verify', '--approval-reference', approval.valueAsString],
        environment: [...initEnvironment,
          { name: 'MARATHON_WORKER_SECRET_ARN', value: secretArns.worker! },
          { name: 'MARATHON_BOOTSTRAP_SECRET_ARN', value: bootstrapExact.valueAsString },
          { name: 'MARATHON_EXPECTED_ACCOUNT', value: account.valueAsString },
        ],
      }],
    });
    const ingress = new ec2.CfnSecurityGroup(this, 'ApiIngress', {
      groupDescription: 'Only ALB to private API tasks', vpcId: importValue('Network', 'VpcId'),
      // Explicit deny-all sentinel prevents EC2's default allow-all egress.
      securityGroupEgress: [{ ipProtocol: 'icmp', fromPort: 252, toPort: 86, cidrIp: '255.255.255.255/32' }],
    });
    const albSg = new ec2.CfnSecurityGroup(this, 'AlbNetwork', {
      groupDescription: 'Only private API Gateway VPC Link to ALB', vpcId: importValue('Network', 'VpcId'),
      securityGroupEgress: [{ ipProtocol: 'tcp', fromPort: 8000, toPort: 8000, destinationSecurityGroupId: ingress.attrGroupId }],
    });
    const linkSg = new ec2.CfnSecurityGroup(this, 'VpcLinkNetwork', {
      groupDescription: 'Only VPC Link to internal ALB port 80', vpcId: importValue('Network', 'VpcId'),
      securityGroupEgress: [{ ipProtocol: 'tcp', fromPort: 80, toPort: 80, destinationSecurityGroupId: albSg.attrGroupId }],
    });
    new ec2.CfnSecurityGroupIngress(this, 'OnlyVpcLinkIngress', {
      groupId: albSg.attrGroupId, ipProtocol: 'tcp', fromPort: 80, toPort: 80, sourceSecurityGroupId: linkSg.attrGroupId,
    });
    new ec2.CfnSecurityGroupIngress(this, 'OnlyAlbIngress', {
      groupId: ingress.attrGroupId, ipProtocol: 'tcp', fromPort: 8000, toPort: 8000, sourceSecurityGroupId: albSg.attrGroupId,
    });
    const alb = new elb.CfnLoadBalancer(this, 'ApiLoadBalancer', {
      name: 'marathon-photo-dev-api', scheme: 'internal', type: 'application',
      subnets: [importValue('Network', 'WorkerSubnet1Id'), importValue('Network', 'WorkerSubnet2Id')], securityGroups: [albSg.attrGroupId],
      loadBalancerAttributes: [{ key: 'access_logs.s3.enabled', value: 'false' }, { key: 'routing.http.drop_invalid_header_fields.enabled', value: 'true' }],
    });
    const target = new elb.CfnTargetGroup(this, 'ApiTargets', {
      name: 'marathon-photo-dev-api',
      port: 8000, protocol: 'HTTP', targetType: 'ip', vpcId: importValue('Network', 'VpcId'),
      healthCheckPath: '/health/ready', matcher: { httpCode: '200' },
    });
    const listener = new elb.CfnListener(this, 'PrivateHttp', {
      loadBalancerArn: alb.ref, port: 80, protocol: 'HTTP',
      defaultActions: [{ type: 'forward', targetGroupArn: target.ref }],
    });
    const link = new gateway.CfnVpcLink(this, 'VpcLink', {
      name: 'marathon-photo-dev-api', securityGroupIds: [linkSg.attrGroupId],
      subnetIds: [importValue('Network', 'WorkerSubnet1Id'), importValue('Network', 'WorkerSubnet2Id')],
      tags: { project: 'marathon-photo', env: 'dev', component: 'hosted-api' },
    });
    const httpApi = new gateway.CfnApi(this, 'HttpApi', {
      name: 'marathon-photo-dev-api', protocolType: 'HTTP', disableExecuteApiEndpoint: false,
      corsConfiguration: { allowOrigins: [dashboard.valueAsString, ...(props.additionalDashboardOrigin ? [gen3Origin(props.additionalDashboardOrigin)] : [])], allowMethods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allowHeaders: ['authorization', 'content-type'], maxAge: 600 },
      tags: { project: 'marathon-photo', env: 'dev', component: 'hosted-api' },
    });
    if (props.gatewayPhase !== 'foundation') {
      const integration = new gateway.CfnIntegration(this, 'PrivateIntegration', {
        apiId: httpApi.ref, integrationType: 'HTTP_PROXY', integrationMethod: 'ANY',
        integrationUri: listener.ref, connectionType: 'VPC_LINK', connectionId: link.ref,
        payloadFormatVersion: '1.0', timeoutInMillis: 30000,
        requestParameters: { 'overwrite:path': '$request.path' },
      });
      const route = new gateway.CfnRoute(this, 'AllApiRoutes', {
        apiId: httpApi.ref, routeKey: '$default', authorizationType: 'NONE',
        target: Fn.join('/', ['integrations', integration.ref]),
      });
      const stage = new gateway.CfnStage(this, 'DefaultStage', {
        apiId: httpApi.ref, stageName: '$default', autoDeploy: true,
        tags: { project: 'marathon-photo', env: 'dev', component: 'hosted-api' },
      });
      stage.addDependency(route);
    }
    const service = new ecs.CfnService(this, 'ApiService', {
      serviceName: 'marathon-photo-dev-api', cluster: cluster.ref, launchType: 'FARGATE',
      desiredCount: desired.valueAsNumber, enableExecuteCommand: false,
      taskDefinition: live ? Fn.conditionIf(databaseReady!.logicalId, task.ref, previousTask!.valueAsString).toString() : task.ref,
      deploymentConfiguration: { deploymentCircuitBreaker: { enable: true, rollback: true }, minimumHealthyPercent: 100, maximumPercent: 200 },
      networkConfiguration: { awsvpcConfiguration: {
        assignPublicIp: 'DISABLED', subnets: [importValue('Network', 'WorkerSubnet1Id'), importValue('Network', 'WorkerSubnet2Id')],
        securityGroups: [importValue('Network', 'DemoApiSecurityGroupId'), ingress.attrGroupId],
      } },
      loadBalancers: [{ containerName: 'api', containerPort: 8000, targetGroupArn: target.ref }],
    });
    service.addResourceDependency(listener);
    for (const [name, value] of Object.entries({
      ClusterName: cluster.ref, ApiTaskDefinition: task.ref, InitializationTaskDefinition: initialization.ref,
      ApiLoadBalancerDns: alb.attrDnsName, ImageRepository: repository.repositoryUri,
      ApiEndpoint: httpApi.attrApiEndpoint, HttpApiId: httpApi.ref, VpcLinkId: link.ref,
      InitializationSecurityGroupId: importValue('Network', 'DemoApiSecurityGroupId'),
      InitializerRoleArn: initializer.roleArn, ExecutionRoleArn: execution.roleArn,
    })) new CfnOutput(this, name, { value });
  }
}
