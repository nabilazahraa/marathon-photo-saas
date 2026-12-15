import { ArnFormat, CfnOutput, CfnParameter, CfnResource, Duration, RemovalPolicy, StackProps, Token, aws_ec2 as ec2, aws_iam as iam, aws_lambda as lambda, aws_lambda_event_sources as sources, aws_events as events, aws_events_targets as targets, aws_logs as logs, aws_rds as rds, aws_s3 as s3, aws_secretsmanager as secretsmanager, aws_sqs as sqs } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, faceCollectionsArn, importValue, publishValues } from './stack-contracts';
import { CDK_ASSETS_BUCKET, WORKER_MAX_CONCURRENCY } from './p6-001-release';

export interface ProcessingStackProps extends StackProps {
  readonly workerAsset?: string;
  readonly enableWorker?: boolean;
  /** Review evidence reference, never a credential. It does not authorize activation. */
  readonly bootstrapEvidence?: string;
  /**
   * P6-001 live configuration (p6-001-release.ts): worker and cleanup code from the
   * WorkerPackageKey parameter, and the activation set in Phase 3 and kept by the release
   * (no concurrency caps, queue link on with at most 8 at once, cleanup schedule on).
   */
  readonly liveRelease?: boolean;
}
export class ProcessingStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevProcessing', props: ProcessingStackProps = {}) {
    if (id !== 'MarathonPhotoDevProcessing') throw new Error('Processing stack name is fixed');
    super(scope, id, props);
    if (props.enableWorker && (!props.workerAsset || !props.bootstrapEvidence?.trim())) {
      throw new Error('Worker activation requires a P3-005 asset and reviewed bootstrap evidence');
    }
    if (props.enableWorker) throw new Error('MS-05 does not permit worker activation');
    if (props.workerAsset !== undefined && !props.workerAsset.trim()) throw new Error('Invalid reviewed worker asset path');
    if (props.liveRelease && props.workerAsset !== undefined) throw new Error('The live configuration takes its code from WorkerPackageKey');
    const live = props.liveRelease === true;
    const packageKey = live ? new CfnParameter(this, 'WorkerPackageKey', {
      // P6-002 (15 Dec 2026): worker packages live under p6-002-worker/, the only prefix the
      // deploy pipeline may write in the shared CDK assets bucket.
      type: 'String', allowedPattern: '^p6-002-worker/[a-f0-9]{64}\\.zip$',
      description: "SHA-256-named worker package under p6-002-worker/ in the CDK assets bucket (main's worker).",
    }) : undefined;
    const packageBucket = live ? s3.Bucket.fromBucketName(this, 'WorkerPackageBucket', CDK_ASSETS_BUCKET) : undefined;
    const packageCode = () => lambda.Code.fromBucket(packageBucket!, packageKey!.valueAsString);
    // Supplied from the separately reviewed security foundation, never created by this stack.
    const runtimeBoundary = iam.ManagedPolicy.fromManagedPolicyArn(this, 'RuntimeBoundary',
      this.formatArn({ service: 'iam', region: '', resource: 'policy',
        resourceName: 'marathon-photo/dev/RuntimeBoundary', arnFormat: ArnFormat.SLASH_RESOURCE_NAME }));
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
    const loginSecrets = { worker: secretsmanager.Secret.fromSecretCompleteArn(this, 'workerLoginView',
      importValue('Database', 'WorkerSecretArn')) };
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
    // P3-021: purge derivatives of tombstoned photos (exact variant prefixes only; the
    // previews bucket holds no other objects the worker may reach, and no ListBucket).
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:DeleteObject'], resources: [previews.arnForObjects('previews/*'), previews.arnForObjects('thumbnails/*')],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue'], resources: [loginSecrets.worker.secretArn],
    }));
    workerRole.addToPolicy(new iam.PolicyStatement({
      actions: ['rekognition:DetectText'], resources: ['*'],
      conditions: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } },
    }));
    // P4-008: face indexing and retention (P4-003) only on per-event marathon-* collections.
    // The live policy lists it last (added after the networking deny in the release).
    const faceStatement = () => new iam.PolicyStatement({
      actions: ['rekognition:CreateCollection', 'rekognition:IndexFaces', 'rekognition:DeleteFaces', 'rekognition:DeleteCollection'],
      resources: [faceCollectionsArn()],
    });
    if (!live) workerRole.addToPolicy(faceStatement());
    // P4-012: person detection (DetectLabels, Person only) so a bib read on a runner is shown
    // without staff review. Read-only image analysis; no collection or stored data. Listed after
    // the face statement, live as in a fresh synthesis.
    const personStatement = () => new iam.PolicyStatement({
      actions: ['rekognition:DetectLabels'], resources: ['*'],
      conditions: { StringEquals: { 'aws:RequestedRegion': 'us-east-1' } },
    });
    if (!live) workerRole.addToPolicy(personStatement());
    const logGroup = new logs.LogGroup(this, 'WorkerLogs', {
      logGroupName: 'MarathonPhotoDev-WorkerLogs-v1',
      retention: logs.RetentionDays.ONE_WEEK, removalPolicy: RemovalPolicy.DESTROY,
    });
    logGroup.grantWrite(workerRole);
    const worker = new lambda.Function(this, 'Worker', {
      functionName: 'marathon-photo-dev-worker',
      runtime: lambda.Runtime.PYTHON_3_13, architecture: lambda.Architecture.ARM_64,
      handler: 'index.handler',
      code: live ? packageCode() : props.workerAsset ? lambda.Code.fromAsset(props.workerAsset) : lambda.Code.fromInline(
        // Failing closed prevents a placeholder acknowledging/deleting a real job.
        "def handler(event, context):\n    raise RuntimeError('WORKER_NOT_INSTALLED')\n",
      ),
      role: workerRole, logGroup,
      timeout: Duration.seconds(120), memorySize: 1024,
      ...(live ? {} : { reservedConcurrentExecutions: 0 }),
      vpc, vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }, securityGroups: [workerSg],
      environment: {
        MARATHON_ENVIRONMENT: 'development', MARATHON_DB_HOST: db.dbInstanceEndpointAddress,
        MARATHON_DB_PORT: db.dbInstanceEndpointPort, MARATHON_DB_NAME: importValue('Database', 'DatabaseName'),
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
      enabled: live, batchSize: 1,
      ...(live ? { maxConcurrency: WORKER_MAX_CONCURRENCY } : {}),
      reportBatchItemFailures: true,
    }));
    // P3-010 source-only scheduling candidate. Scope is explicit; no tenant enumeration.
    // Historical definition: rule and function disabled. liveRelease: both on (P6-001).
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
      handler: live || props.workerAsset ? 'marathon_api.worker.reconcile.cleanup_handler' : 'index.handler',
      code: live ? packageCode() : props.workerAsset ? lambda.Code.fromAsset(props.workerAsset) : lambda.Code.fromInline(
        "def handler(event, context):\n    raise RuntimeError('CLEANUP_NOT_INSTALLED')\n",
      ),
      role: workerRole, logGroup, timeout: Duration.seconds(180), memorySize: 1024,
      ...(live ? {} : { reservedConcurrentExecutions: 0 }),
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
      ruleName: 'marathon-photo-dev-upload-cleanup', enabled: live,
      schedule: events.Schedule.rate(Duration.minutes(5)),
    });
    cleanupSchedule.addTarget(new targets.LambdaFunction(cleanup, {
      event: events.RuleTargetInput.fromObject({
        organization_id: cleanupOrganization.valueAsString, event_id: cleanupEvent.valueAsString,
        cleanup_uploads: true, cleanup_limit: 25, limit: 100,
        purge_deleted_photos: true, purge_limit: 25, // P3-021, same invocation
        purge_face_data: true, // P4-008: event face data due at gallery close or 90 days, all events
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
    if (live) workerRole.addToPolicy(faceStatement());
    if (live) workerRole.addToPolicy(personStatement());

    publishValues(this, 'Processing', { WorkerFunctionName: worker.functionName, CleanupFunctionName: cleanup.functionName });
    new CfnOutput(this, 'WorkerRoleArn', { value: workerRole.roleArn });
    const identities: Record<string, string> = {
      'AWS::Lambda::EventSourceMapping': 'WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661',
      'AWS::Lambda::Permission': 'UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F',
    };
    for (const item of this.node.findAll()) if (item instanceof CfnResource && identities[item.cfnResourceType]) {
      item.overrideLogicalId(identities[item.cfnResourceType]!);
    }
  }
}
