import {
  ArnFormat, Aws, CfnCondition, CfnOutput, CfnParameter, CfnRule, Duration, Fn,
  RemovalPolicy, Stack, StackProps, Tags,
  aws_cloudwatch as cloudwatch,
  aws_cloudwatch_actions as actions, aws_ec2 as ec2, aws_iam as iam,
  aws_lambda as lambda, aws_lambda_event_sources as sources,
  aws_events as events, aws_events_targets as targets,
  aws_logs as logs, aws_rds as rds, aws_s3 as s3,
  aws_secretsmanager as secretsmanager, aws_sns as sns, aws_sqs as sqs,
} from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { CfnResource, Token } from 'aws-cdk-lib';
import { DevelopmentStack, importValue } from './stack-contracts';

export interface DevStackProps extends StackProps {
  /** Directory containing index.py/handler and its packaged Python dependencies (P3-005). */
  readonly workerAsset?: string;
  readonly enableWorker?: boolean;
  /** Evidence reference, never a credential; independent bootstrap review is still required. */
  readonly bootstrapEvidence?: string;
}

export class TransitionalConsumerStack extends DevelopmentStack {
  constructor(scope: Construct, id: string, props: DevStackProps = {}) {
    super(scope, id, props);
    if (props.enableWorker) throw new Error('MS-04 transitional workers must remain disabled');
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
    const vpc = ec2.Vpc.fromVpcAttributes(this, 'NetworkView', {
      vpcId: importValue('Network', 'VpcId'),
      availabilityZones: [importValue('Network', 'WorkerSubnet1Az'), importValue('Network', 'WorkerSubnet2Az')],
      privateSubnetIds: [importValue('Network', 'WorkerSubnet1Id'), importValue('Network', 'WorkerSubnet2Id')],
    });
    const workerSg = ec2.SecurityGroup.fromSecurityGroupId(this, 'WorkerNetworkView',
      importValue('Network', 'WorkerSecurityGroupId'), { mutable: false });
    const originals = s3.Bucket.fromBucketAttributes(this, 'OriginalsView', {
      bucketName: importValue('Storage', 'OriginalsBucketName'), bucketArn: importValue('Storage', 'OriginalsBucketArn'),
    });
    const previews = s3.Bucket.fromBucketAttributes(this, 'PreviewsView', {
      bucketName: importValue('Storage', 'PreviewsBucketName'), bucketArn: importValue('Storage', 'PreviewsBucketArn'),
    });
    const queue = sqs.Queue.fromQueueAttributes(this, 'ProcessingView', { fifo: false,
      queueArn: importValue('Messaging', 'ProcessingQueueArn'), queueUrl: importValue('Messaging', 'ProcessingQueueUrl'),
      queueName: importValue('Messaging', 'ProcessingQueueName'),
    });
    const dlq = sqs.Queue.fromQueueAttributes(this, 'DeadLetterView', { fifo: false,
      queueArn: importValue('Messaging', 'DeadLetterQueueArn'), queueUrl: importValue('Messaging', 'DeadLetterQueueUrl'),
      queueName: importValue('Messaging', 'DeadLetterQueueName'),
    });
    const db = rds.DatabaseInstance.fromDatabaseInstanceAttributes(this, 'DatabaseView', {
      instanceIdentifier: importValue('Database', 'Identifier'), instanceEndpointAddress: importValue('Database', 'EndpointAddress'),
      port: Token.asNumber(importValue('Database', 'EndpointPort')), securityGroups: [],
    });
    const loginSecrets = Object.fromEntries(['app', 'identity', 'worker', 'public'].map(component => [component,
      secretsmanager.Secret.fromSecretCompleteArn(this, `${component}LoginView`,
        importValue('Database', `${component[0]!.toUpperCase()}${component.slice(1)}SecretArn`)),
    ])) as Record<'app' | 'identity' | 'worker' | 'public', secretsmanager.ISecret>;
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
    // Both retained DLQ statements are producer-owned in Messaging using exact C1.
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
      principals: [new iam.ServicePrincipal('cloudwatch.amazonaws.com')],
      actions: ['sns:Publish'], resources: [alerts.topicArn],
      conditions: { StringEquals: { 'aws:SourceAccount': this.account },
        ArnLike: { 'aws:SourceArn': this.formatArn({ service: 'cloudwatch', resource: 'alarm', resourceName: 'marathon-photo-dev-*', arnFormat: ArnFormat.COLON_RESOURCE_NAME }) } },
    }));
    // Preserve the operational notification path alongside retained resources.
    (alerts.node.findChild('Policy') as sns.TopicPolicy).applyRemovalPolicy(RemovalPolicy.RETAIN);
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

    // Temporary handoffs only; producer outputs live solely in their v1 owners.
    for (const [name, value] of Object.entries({ WorkerFunctionName: worker.functionName, WorkerRoleArn: workerRole.roleArn,
      UploadRoleArn: uploadRole.roleArn, DemoApiRoleArn: demoApiRole.roleArn,
      AlertsTopicArn: alerts.topicArn, DashboardName: dashboard.dashboardName,
      AlertApprovalReference: alertApproval.valueAsString,
    })) new CfnOutput(this, name, { value });
    const mapping = this.node.findAll().find(item => item instanceof CfnResource
      && item.cfnResourceType === 'AWS::Lambda::EventSourceMapping') as CfnResource;
    mapping.overrideLogicalId('WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661');
  }
}
