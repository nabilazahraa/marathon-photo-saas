import {
  ArnFormat, Aws, CfnCondition, CfnOutput, CfnParameter, CfnRule, Duration, Fn,
  RemovalPolicy, Stack, StackProps, Tags,
  aws_budgets as budgets, aws_cloudwatch as cloudwatch,
  aws_cloudwatch_actions as actions, aws_ec2 as ec2, aws_iam as iam,
  aws_lambda as lambda, aws_lambda_event_sources as sources,
  aws_events as events, aws_events_targets as targets,
  aws_logs as logs, aws_rds as rds, aws_s3 as s3,
  aws_secretsmanager as secretsmanager, aws_sns as sns, aws_sqs as sqs,
} from 'aws-cdk-lib';
import { Construct } from 'constructs';

export interface DevStackProps extends StackProps {
  /** Directory containing index.py/handler and its packaged Python dependencies (P3-005). */
  readonly workerAsset?: string;
  readonly enableWorker?: boolean;
  /** Evidence reference, never a credential; independent bootstrap review is still required. */
  readonly bootstrapEvidence?: string;
}

export class DevStack extends Stack {
  constructor(scope: Construct, id: string, props: DevStackProps = {}) {
    super(scope, id, props);
    if (props.env?.region && props.env.region !== 'us-east-1') {
      throw new Error('Only the approved development region us-east-1 is supported');
    }
    if (props.enableWorker && (!props.workerAsset || !props.bootstrapEvidence?.trim())) {
      throw new Error('Worker activation requires a P3-005 asset and reviewed bootstrap evidence');
    }
    Tags.of(this).add('env', 'dev');
    Tags.of(this).add('project', 'marathon-photo');
    Tags.of(this).add('task', 'P3-002');

    const approvedAccount = new CfnParameter(this, 'ApprovedDevAccount', {
      type: 'String', allowedPattern: '[0-9]{12}',
      description: 'Owner-verified existing non-production account; supply only after production_aws approval.',
    });
    // Supplied from the separately reviewed security foundation, never created by this stack.
    const runtimeBoundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'RuntimeBoundary',
      this.formatArn({ service: 'iam', region: '', resource: 'policy',
        resourceName: 'marathon-photo/dev/RuntimeBoundary', arnFormat: ArnFormat.SLASH_RESOURCE_NAME }));
    const alertEmail = new CfnParameter(this, 'ApprovedAlertEmail', {
      type: 'String', noEcho: true, minLength: 3, maxLength: 254,
      allowedPattern: '[^\\s@]+@[^\\s@]+\\.[^\\s@]+',
      description: 'Owner-approved monitored SNS email destination; provide privately at deployment, never in context/source.',
    });
    const alertApproval = new CfnParameter(this, 'AlertDestinationApproval', {
      type: 'String', minLength: 1, allowedPattern: '.*\\S.*',
      description: 'Required reference to owner approval of the notification destination; not approval by itself.',
    });
    new CfnRule(this, 'DevelopmentDeploymentOnly', {
      assertions: [
        { assert: Fn.conditionEquals(Fn.ref('AWS::AccountId'), approvedAccount.valueAsString),
          assertDescription: 'Target must match the owner-approved development account.' },
        { assert: Fn.conditionEquals(Fn.ref('AWS::Region'), 'us-east-1'),
          assertDescription: 'Development resources are restricted to us-east-1.' },
      ],
    });

    const vpc = new ec2.Vpc(this, 'Network', {
      ipAddresses: ec2.IpAddresses.cidr('10.42.0.0/16'), maxAzs: 2,
      // Deliberate dev cost/availability tradeoff. S3 bypasses NAT via its free endpoint.
      natGateways: 1,
      subnetConfiguration: [
        { name: 'egress', subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24, mapPublicIpOnLaunch: false },
        { name: 'worker', subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS, cidrMask: 24 },
        { name: 'database', subnetType: ec2.SubnetType.PRIVATE_ISOLATED, cidrMask: 24 },
      ],
      gatewayEndpoints: { S3: { service: ec2.GatewayVpcEndpointAwsService.S3 } },
    });
    const workerSg = new ec2.SecurityGroup(this, 'WorkerNetwork', { vpc, allowAllOutbound: false });
    const apiSg = new ec2.SecurityGroup(this, 'DemoApiNetwork', { vpc, allowAllOutbound: false });
    const dbSg = new ec2.SecurityGroup(this, 'DatabaseNetwork', { vpc, allowAllOutbound: false });
    for (const client of [workerSg, apiSg]) {
      client.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'AWS APIs over TLS through NAT/S3 endpoint');
      client.addEgressRule(dbSg, ec2.Port.tcp(5432), 'PostgreSQL TLS');
      dbSg.addIngressRule(client, ec2.Port.tcp(5432), 'Only worker and future private demo API');
    }

    const bucket = (name: string): s3.Bucket => {
      const result = new s3.Bucket(this, name, {
        blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
        encryption: s3.BucketEncryption.S3_MANAGED,
        objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
        enforceSSL: true, minimumTLSVersion: 1.2,
        versioned: false, removalPolicy: RemovalPolicy.RETAIN,
        lifecycleRules: [{ id: 'AbortAbandonedMultipart', abortIncompleteMultipartUploadAfter: Duration.days(1) }],
      });
      // Retaining only the bucket would otherwise remove its TLS denies on stack deletion.
      result.policy!.applyRemovalPolicy(RemovalPolicy.RETAIN);
      return result;
    };
    const originals = bucket('Originals');
    // Browser part uploads (P3-024): one exact dashboard origin, PUT only, only the signed
    // checksum header (browsers set Content-Length themselves), ETag readable for completion.
    // Empty by default: no CORS rule exists until the owner-approved origin is supplied.
    const uploadOrigin = new CfnParameter(this, 'UploadOrigin', {
      type: 'String', default: '',
      allowedPattern: '^$|^https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:[0-9]{1,5})?$|^http://localhost(:[0-9]{1,5})?$',
      description: 'Exact dashboard origin allowed to PUT presigned original parts (https, or http://localhost for local development). Empty disables browser uploads.',
    });
    const browserUploads = new CfnCondition(this, 'BrowserUploadsEnabled', {
      expression: Fn.conditionNot(Fn.conditionEquals(uploadOrigin.valueAsString, '')),
    });
    (originals.node.defaultChild as s3.CfnBucket).addPropertyOverride('CorsConfiguration', Fn.conditionIf(
      browserUploads.logicalId,
      { CorsRules: [{ Id: 'BrowserPartUploads', AllowedMethods: ['PUT'], AllowedOrigins: [uploadOrigin.valueAsString],
        AllowedHeaders: ['x-amz-checksum-sha256'], ExposedHeaders: ['ETag'], MaxAge: 600 }] },
      Aws.NO_VALUE,
    ));
    const previews = bucket('Previews');
    // No S3 notifications: only the authorized complete API enqueues jobs (#24).

    const dlq = new sqs.Queue(this, 'ProcessingDeadLetter', {
      encryption: sqs.QueueEncryption.SQS_MANAGED, enforceSSL: true,
      retentionPeriod: Duration.days(14), removalPolicy: RemovalPolicy.RETAIN,
    });
    const queue = new sqs.Queue(this, 'Processing', {
      queueName: 'marathon-photo-dev-processing',
      encryption: sqs.QueueEncryption.SQS_MANAGED, enforceSSL: true,
      visibilityTimeout: Duration.seconds(720), retentionPeriod: Duration.days(4),
      receiveMessageWaitTime: Duration.seconds(20),
      // Receives are not attempts (lease waits, guard rejections, outages and duplicate
      // publishes also consume them), so stay well above the database budget of 5 (P3-005 M3).
      deadLetterQueue: { queue: dlq, maxReceiveCount: 20 },
      removalPolicy: RemovalPolicy.RETAIN,
    });
    for (const item of [queue, dlq]) {
      // Queue policy is a child construct; keep the deny with the retained queue.
      (item.node.findChild('Policy') as sqs.QueuePolicy).applyRemovalPolicy(RemovalPolicy.RETAIN);
    }
    // Restrict which source queue can target this DLQ. This avoids a construct dependency cycle.
    (dlq.node.defaultChild as sqs.CfnQueue).redriveAllowPolicy = {
      redrivePermission: 'byQueue', sourceQueueArns: [this.formatArn({
        service: 'sqs', resource: 'marathon-photo-dev-processing', arnFormat: ArnFormat.NO_RESOURCE_NAME,
      })],
    };

    const db = new rds.DatabaseInstance(this, 'Database', {
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED }, securityGroups: [dbSg],
      engine: rds.DatabaseInstanceEngine.postgres({ version: rds.PostgresEngineVersion.of('17.6', '17') }),
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T4G, ec2.InstanceSize.MICRO),
      databaseName: 'marathon_photo_dev', port: 5432, multiAz: false,
      publiclyAccessible: false, storageEncrypted: true, storageType: rds.StorageType.GP3,
      allocatedStorage: 20, maxAllocatedStorage: 30,
      credentials: rds.Credentials.fromGeneratedSecret('marathon_bootstrap', { secretName: 'marathon-photo/dev/bootstrap' }),
      parameterGroup: new rds.ParameterGroup(this, 'DatabaseParameters', {
        engine: rds.DatabaseInstanceEngine.postgres({ version: rds.PostgresEngineVersion.of('17.6', '17') }),
        parameters: {
          'rds.force_ssl': '1', 'log_statement': 'none',
          // SQL and parameter values can contain personal data. Do not export database logs.
          'log_min_error_statement': 'panic', 'log_min_duration_statement': '-1',
          'log_min_messages': 'panic', 'log_error_verbosity': 'terse',
          'log_parameter_max_length_on_error': '0',
        },
      }),
      backupRetention: Duration.days(1), deleteAutomatedBackups: false,
      deletionProtection: true, removalPolicy: RemovalPolicy.SNAPSHOT,
      autoMinorVersionUpgrade: true, allowMajorVersionUpgrade: false,
      enablePerformanceInsights: false,
    });
    db.secret?.applyRemovalPolicy(RemovalPolicy.RETAIN);
    // db.secret is a target attachment; retain the generated Secret itself as well.
    (db.node.findChild('Secret') as rds.DatabaseSecret).applyRemovalPolicy(RemovalPolicy.RETAIN);

    // Generate independent passwords without ever resolving them at synth or into Lambda env.
    // Secret creation does NOT create PostgreSQL roles or apply grants; see the bootstrap runbook.
    const loginSecrets = Object.fromEntries(['app', 'identity', 'worker', 'public'].map(component => {
      const secret = new secretsmanager.Secret(this, `${component}Login`, {
        secretName: `marathon-photo/dev/${component}`,
        description: `Dev ${component} LOGIN only; bootstrap must bind it to marathon_${component}_role`,
        generateSecretString: {
          secretStringTemplate: JSON.stringify({ username: `marathon_${component}`, dbname: 'marathon_photo_dev' }),
          generateStringKey: 'password', passwordLength: 40, excludePunctuation: true,
        },
      });
      secret.applyRemovalPolicy(RemovalPolicy.RETAIN);
      return [component, secret];
    })) as Record<'app' | 'identity' | 'worker' | 'public', secretsmanager.Secret>;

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
    const uploadRole = new iam.Role(this, 'UploadRole', {
      roleName: 'MarathonPhotoDev-Upload', path: '/marathon-photo/dev/', permissionsBoundary: runtimeBoundary,
      assumedBy: new iam.ArnPrincipal(demoApiRole.roleArn), maxSessionDuration: Duration.hours(1),
      description: 'Server-side multipart presigning only after live photographer assignment checks.',
    });
    uploadRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:PutObject', 's3:AbortMultipartUpload', 's3:ListMultipartUploadParts'],
      resources: [originals.arnForObjects('originals/*')],
    }));
    demoApiRole.addToPolicy(new iam.PolicyStatement({ actions: ['sts:AssumeRole'], resources: [uploadRole.roleArn] }));

    const workerRole = new iam.Role(this, 'WorkerRole', {
      roleName: 'MarathonPhotoDev-Worker', path: '/marathon-photo/dev/', permissionsBoundary: runtimeBoundary,
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
    });
    // Use inline policies instead of broad AWS managed execution policies.
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['ec2:CreateNetworkInterface', 'ec2:DescribeNetworkInterfaces', 'ec2:DescribeSubnets',
        'ec2:DeleteNetworkInterface', 'ec2:AssignPrivateIpAddresses', 'ec2:UnassignPrivateIpAddresses'],
      resources: ['*'], // Lambda VPC ENI APIs require wildcard resource support; see runbook.
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject'], resources: [originals.arnForObjects('originals/*')],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:AbortMultipartUpload', 's3:ListMultipartUploadParts'],
      resources: [originals.arnForObjects('originals/*')],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:DeleteObject'], resources: [originals.arnForObjects('originals/*')],
      conditions: { Null: { 's3:if-match': 'false' }, StringNotEquals: { 's3:if-match': '*' } },
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['sqs:SendMessage'], resources: [queue.queueArn],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:PutObject'], resources: [previews.arnForObjects('previews/*'), previews.arnForObjects('thumbnails/*')],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue'], resources: [loginSecrets.worker.secretArn],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['rekognition:DetectText'], resources: ['*'],
      conditions: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } },
    }));
    const logGroup = new logs.LogGroup(this, 'WorkerLogs', {
      retention: logs.RetentionDays.ONE_WEEK, removalPolicy: RemovalPolicy.DESTROY,
    });
    logGroup.grantWrite(workerRole);
    const worker = new lambda.Function(this, 'Worker', {
      functionName: 'marathon-photo-dev-worker',
      runtime: lambda.Runtime.PYTHON_3_13, architecture: lambda.Architecture.ARM_64,
      handler: 'index.handler',
      code: props.workerAsset ? lambda.Code.fromAsset(props.workerAsset) : lambda.Code.fromInline(
        // Failing closed prevents a placeholder acknowledging/deleting a real job.
        "def handler(event, context):\n    raise RuntimeError('WORKER_NOT_INSTALLED')\n",
      ),
      role: workerRole, logGroup,
      timeout: Duration.seconds(120), memorySize: 1024,
      reservedConcurrentExecutions: props.enableWorker ? 2 : 0,
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }, securityGroups: [workerSg],
      environment: {
        MARATHON_ENVIRONMENT: 'development', MARATHON_DB_HOST: db.dbInstanceEndpointAddress,
        MARATHON_DB_PORT: db.dbInstanceEndpointPort, MARATHON_DB_NAME: 'marathon_photo_dev',
        MARATHON_WORKER_SECRET_ARN: loginSecrets.worker.secretArn,
        MARATHON_ORIGINALS_BUCKET: originals.bucketName, MARATHON_PREVIEWS_BUCKET: previews.bucketName,
        MARATHON_PROCESSING_QUEUE_URL: queue.queueUrl,
        MARATHON_WORKER_QUEUE_URL: queue.queueUrl, MARATHON_WORKER_QUEUE_ARN: queue.queueArn,
        MARATHON_WORKER_DLQ_URL: dlq.queueUrl, MARATHON_WORKER_DLQ_ARN: dlq.queueArn,
        MARATHON_WORKER_DB_HOST: db.dbInstanceEndpointAddress,
        MARATHON_WORKER_DB_PORT: db.dbInstanceEndpointPort,
        MARATHON_WORKER_DB_SSLROOTCERT: '/var/task/certs/global-bundle.pem',
        MARATHON_BIOMETRICS_ENABLED: 'false',
      },
    });
    worker.addEventSource(new sources.SqsEventSource(queue, {
      enabled: props.enableWorker ?? false, batchSize: 1,
      reportBatchItemFailures: true, maxConcurrency: 2,
    }));
    // P3-010 source-only scheduling candidate. Scope is explicit; no tenant enumeration.
    // Both the rule and its separate function remain disabled, even when enableWorker is true.
    const cleanupOrganization = new CfnParameter(this, 'CleanupOrganizationId', {
      type: 'String', default: '00000000-0000-0000-0000-000000000000',
      allowedPattern: '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
      description: 'Separately approved trusted cleanup tenant scope; never inferred from queue input.',
    });
    const cleanupEvent = new CfnParameter(this, 'CleanupEventId', {
      type: 'String', default: '00000000-0000-0000-0000-000000000000',
      allowedPattern: '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
      description: 'Assigned event for the disabled recovery schedule. Add reviewed scopes as needed.',
    });
    const cleanup = new lambda.Function(this, 'UploadCleanup', {
      functionName: 'marathon-photo-dev-upload-cleanup',
      runtime: lambda.Runtime.PYTHON_3_13, architecture: lambda.Architecture.ARM_64,
      handler: props.workerAsset ? 'marathon_api.worker.reconcile.cleanup_handler' : 'index.handler',
      code: props.workerAsset ? lambda.Code.fromAsset(props.workerAsset) : lambda.Code.fromInline(
        "def handler(event, context):\n    raise RuntimeError('CLEANUP_NOT_INSTALLED')\n",
      ),
      role: workerRole, logGroup, timeout: Duration.seconds(180), memorySize: 1024,
      reservedConcurrentExecutions: 0,
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }, securityGroups: [workerSg],
      environment: {
        MARATHON_ENVIRONMENT: 'development',
        MARATHON_WORKER_SECRET_ARN: loginSecrets.worker.secretArn,
        MARATHON_WORKER_DB_HOST: db.dbInstanceEndpointAddress,
        MARATHON_WORKER_DB_PORT: db.dbInstanceEndpointPort,
        MARATHON_WORKER_DB_SSLROOTCERT: '/var/task/certs/global-bundle.pem',
        MARATHON_ORIGINALS_BUCKET: originals.bucketName, MARATHON_PREVIEWS_BUCKET: previews.bucketName,
        MARATHON_WORKER_QUEUE_URL: queue.queueUrl, MARATHON_WORKER_QUEUE_ARN: queue.queueArn,
        MARATHON_WORKER_DLQ_URL: dlq.queueUrl, MARATHON_WORKER_DLQ_ARN: dlq.queueArn,
        MARATHON_BIOMETRICS_ENABLED: 'false',
      },
    });
    const cleanupSchedule = new events.Rule(this, 'UploadCleanupSchedule', {
      ruleName: 'marathon-photo-dev-upload-cleanup', enabled: false,
      schedule: events.Schedule.rate(Duration.minutes(5)),
    });
    cleanupSchedule.addTarget(new targets.LambdaFunction(cleanup, {
      event: events.RuleTargetInput.fromObject({
        organization_id: cleanupOrganization.valueAsString, event_id: cleanupEvent.valueAsString,
        cleanup_uploads: true, cleanup_limit: 25, limit: 100,
      }), retryAttempts: 2, maxEventAge: Duration.hours(1), deadLetterQueue: dlq,
    }));
    // Only SQS redrive and the cleanup rule's failed deliveries may land in the DLQ (P3-005 M3).
    dlq.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'DenyDirectDeadLetterSend', effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
      actions: ['sqs:SendMessage'], resources: [dlq.queueArn],
      conditions: { ArnNotEquals: { 'aws:SourceArn': cleanupSchedule.ruleArn } },
    }));
    // Function code must never be able to manipulate Lambda's networking permissions.
    workerRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.DENY,
      actions: ['ec2:CreateNetworkInterface', 'ec2:DeleteNetworkInterface',
        'ec2:DescribeNetworkInterfaces', 'ec2:DescribeSubnets', 'ec2:AssignPrivateIpAddresses', 'ec2:UnassignPrivateIpAddresses'],
      resources: ['*'], conditions: { ArnEquals: { 'lambda:SourceFunctionArn': [this.formatArn({
        service: 'lambda', resource: 'function', resourceName: 'marathon-photo-dev-worker', arnFormat: ArnFormat.COLON_RESOURCE_NAME,
      }), this.formatArn({ service: 'lambda', resource: 'function',
        resourceName: 'marathon-photo-dev-upload-cleanup', arnFormat: ArnFormat.COLON_RESOURCE_NAME })] } },
    }));

    const alerts = new sns.Topic(this, 'Alerts', { enforceSSL: true });
    alerts.applyRemovalPolicy(RemovalPolicy.RETAIN);
    // Required private deployment input; SNS confirmation and a delivery test remain manual gates.
    const alertSubscription = new sns.CfnSubscription(this, 'ApprovedAlertSubscription', {
      topicArn: alerts.topicArn, protocol: 'email', endpoint: alertEmail.valueAsString,
    });
    alertSubscription.applyRemovalPolicy(RemovalPolicy.RETAIN);
    alerts.addToResourcePolicy(new iam.PolicyStatement({
      principals: [new iam.ServicePrincipal('budgets.amazonaws.com')],
      actions: ['sns:Publish'], resources: [alerts.topicArn],
      conditions: { StringEquals: { 'aws:SourceAccount': this.account },
        ArnEquals: { 'aws:SourceArn': this.formatArn({ service: 'budgets', region: '', resource: 'budget', resourceName: 'MarathonPhotoDev', arnFormat: ArnFormat.SLASH_RESOURCE_NAME }) } },
    }));
    alerts.addToResourcePolicy(new iam.PolicyStatement({
      principals: [new iam.ServicePrincipal('cloudwatch.amazonaws.com')],
      actions: ['sns:Publish'], resources: [alerts.topicArn],
      conditions: { StringEquals: { 'aws:SourceAccount': this.account },
        ArnLike: { 'aws:SourceArn': this.formatArn({ service: 'cloudwatch', resource: 'alarm', resourceName: 'marathon-photo-dev-*', arnFormat: ArnFormat.COLON_RESOURCE_NAME }) } },
    }));
    const monthlyBudget = new budgets.CfnBudget(this, 'MonthlyBudget', {
      budget: {
        budgetName: 'MarathonPhotoDev', budgetType: 'COST', timeUnit: 'MONTHLY',
        budgetLimit: { amount: 150, unit: 'USD' },
        // Account-wide: includes untaggable/shared costs and retained resources.
      },
      notificationsWithSubscribers: [50, 80, 100].map(threshold => ({
        notification: { comparisonOperator: 'GREATER_THAN', notificationType: 'ACTUAL', threshold, thresholdType: 'PERCENTAGE' },
        subscribers: [{ subscriptionType: 'SNS', address: alerts.topicArn }],
      })),
    });
    // Cost monitoring must outlive stack teardown while retained storage/backups incur charges.
    monthlyBudget.applyRemovalPolicy(RemovalPolicy.RETAIN);
    (alerts.node.findChild('Policy') as sns.TopicPolicy).applyRemovalPolicy(RemovalPolicy.RETAIN);
    // Budgets validates topic permissions at creation; do not race its SNS policy.
    monthlyBudget.node.addDependency(alerts.node.findChild('Policy'));
    monthlyBudget.node.addDependency(alertSubscription);
    const alarm = (name: string, metric: cloudwatch.IMetric, threshold: number, comparisonOperator = cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD): void => {
      const item = new cloudwatch.Alarm(this, name, {
        alarmName: `marathon-photo-dev-${name}`,
        metric, threshold, evaluationPeriods: 1, comparisonOperator,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
      });
      item.addAlarmAction(new actions.SnsAction(alerts));
    };
    alarm('DeadLetterVisible', dlq.metricApproximateNumberOfMessagesVisible({ statistic: 'Maximum', period: Duration.minutes(5) }), 1);
    alarm('QueueAge', queue.metricApproximateAgeOfOldestMessage({ statistic: 'Maximum', period: Duration.minutes(5) }), 900);
    alarm('WorkerErrors', worker.metricErrors({ statistic: 'Sum', period: Duration.minutes(5) }), 1);
    alarm('CleanupErrors', cleanup.metricErrors({ statistic: 'Sum', period: Duration.minutes(5) }), 1);
    alarm('WorkerThrottles', worker.metricThrottles({ statistic: 'Sum', period: Duration.minutes(5) }), 1);
    alarm('DatabaseLowStorage', db.metricFreeStorageSpace({ statistic: 'Minimum', period: Duration.minutes(5) }), 5 * 1024 ** 3, cloudwatch.ComparisonOperator.LESS_THAN_THRESHOLD);
    alarm('DatabaseCpu', db.metricCPUUtilization({ statistic: 'Average', period: Duration.minutes(5) }), 80);
    const dashboard = new cloudwatch.Dashboard(this, 'Operations', {
      dashboardName: 'MarathonPhotoDev',
      widgets: [[new cloudwatch.GraphWidget({ title: 'Queue and DLQ depth', left: [queue.metricApproximateNumberOfMessagesVisible(), dlq.metricApproximateNumberOfMessagesVisible()] }),
        new cloudwatch.GraphWidget({ title: 'Worker errors and throttles', left: [worker.metricErrors(), worker.metricThrottles()] })],
        [new cloudwatch.GraphWidget({ title: 'Database CPU / connections', left: [db.metricCPUUtilization()], right: [db.metricDatabaseConnections()] })]],
    });

    for (const [name, value] of Object.entries({
      OriginalsBucket: originals.bucketName, PreviewsBucket: previews.bucketName,
      ProcessingQueueUrl: queue.queueUrl, ProcessingQueueArn: queue.queueArn, DeadLetterQueueUrl: dlq.queueUrl,
      WorkerFunctionName: worker.functionName, WorkerRoleArn: workerRole.roleArn,
      UploadRoleArn: uploadRole.roleArn, DemoApiRoleArn: demoApiRole.roleArn,
      DemoApiSecurityGroupId: apiSg.securityGroupId, VpcId: vpc.vpcId,
      DatabaseEndpoint: db.dbInstanceEndpointAddress, DatabasePort: db.dbInstanceEndpointPort,
      DatabaseIdentifier: db.instanceIdentifier,
      DatabaseBootstrapSecretArn: db.secret!.secretArn,
      AppSecretArn: loginSecrets.app.secretArn, IdentitySecretArn: loginSecrets.identity.secretArn,
      WorkerSecretArn: loginSecrets.worker.secretArn, PublicSecretArn: loginSecrets.public.secretArn,
      AlertsTopicArn: alerts.topicArn, DashboardName: dashboard.dashboardName,
      AlertApprovalReference: alertApproval.valueAsString,
    })) new CfnOutput(this, name, { value });
  }
}
