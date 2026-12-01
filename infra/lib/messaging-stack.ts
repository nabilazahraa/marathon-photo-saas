import { CfnResource, StackProps, Tags, Fn, Duration, RemovalPolicy, ArnFormat, Aws, CfnParameter, CfnCondition, aws_ec2 as ec2, aws_rds as rds, aws_secretsmanager as secretsmanager, aws_s3 as s3, aws_sqs as sqs, aws_iam as iam } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, publishValues, importValue, cleanupRuleArn } from './stack-contracts';

export class MessagingStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevMessaging', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevMessaging') throw new Error('Messaging stack name is fixed');
    super(scope, id, props);
    const dlq = new sqs.Queue(this, 'ProcessingDeadLetter', {
      queueName: 'MarathonPhotoDev-ProcessingDeadLetter-v1',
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

    dlq.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowEventRuleMarathonPhotoDevUploadCleanupScheduleAC19AB70',
      principals: [new iam.ServicePrincipal('events.amazonaws.com')], actions: ['sqs:SendMessage'],
      resources: [dlq.queueArn], conditions: { ArnEquals: { 'aws:SourceArn': cleanupRuleArn() } },
    }));
    dlq.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'DenyDirectDeadLetterSend', effect: iam.Effect.DENY, principals: [new iam.AnyPrincipal()],
      actions: ['sqs:SendMessage'], resources: [dlq.queueArn],
      conditions: { ArnNotEquals: { 'aws:SourceArn': cleanupRuleArn() } },
    }));
    publishValues(this, 'Messaging', { ProcessingQueueUrl: queue.queueUrl, ProcessingQueueArn: queue.queueArn,
      ProcessingQueueName: queue.queueName, DeadLetterQueueUrl: dlq.queueUrl, DeadLetterQueueArn: dlq.queueArn,
      DeadLetterQueueName: dlq.queueName });
  }
}
