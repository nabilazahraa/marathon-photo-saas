import { ArnFormat, CfnOutput, CfnParameter, Duration, RemovalPolicy, StackProps, aws_cloudwatch as cloudwatch, aws_cloudwatch_actions as actions, aws_iam as iam, aws_rds as rds, aws_sns as sns, aws_sqs as sqs } from 'aws-cdk-lib';
import { Construct } from 'constructs';
import { DevelopmentStack, importValue } from './stack-contracts';

export class MonitoringStack extends DevelopmentStack {
  constructor(scope: Construct, id = 'MarathonPhotoDevMonitoring', props: StackProps = {}) {
    if (id !== 'MarathonPhotoDevMonitoring') throw new Error('Monitoring stack name is fixed');
    super(scope, id, props);
    const alertEmail = new CfnParameter(this, 'ApprovedAlertEmail', {
      type: 'String', noEcho: true, minLength: 3, maxLength: 254,
      allowedPattern: '[^\\s@]+@[^\\s@]+\\.[^\\s@]+',
      description: 'Owner-approved monitored SNS email destination; provide privately at deployment, never in context/source.',
    });
    const alertApproval = new CfnParameter(this, 'AlertDestinationApproval', {
      type: 'String', minLength: 1, allowedPattern: '.*\\S.*',
      description: 'Required reference to owner approval of the notification destination; not approval by itself.',
    });
    // Read-only metric views. Only names/identifier render as imports; no grants or mutations.
    const queueName = importValue('Messaging', 'ProcessingQueueName');
    const dlqName = importValue('Messaging', 'DeadLetterQueueName');
    const queue = sqs.Queue.fromQueueAttributes(this, 'ProcessingView', { queueName,
      queueArn: this.formatArn({ service: 'sqs', resource: queueName, arnFormat: ArnFormat.NO_RESOURCE_NAME }) });
    const dlq = sqs.Queue.fromQueueAttributes(this, 'DeadLetterView', { queueName: dlqName,
      queueArn: this.formatArn({ service: 'sqs', resource: dlqName, arnFormat: ArnFormat.NO_RESOURCE_NAME }) });
    // Exact metric dimensions use the exported names directly, without parsing a synthesized ARN.
    const functionMetrics = (functionName: string) => ({
      metricErrors: (props: cloudwatch.MetricOptions = {}) => new cloudwatch.Metric({
        namespace: 'AWS/Lambda', metricName: 'Errors', dimensionsMap: { FunctionName: functionName }, statistic: 'Sum', ...props,
      }),
      metricThrottles: (props: cloudwatch.MetricOptions = {}) => new cloudwatch.Metric({
        namespace: 'AWS/Lambda', metricName: 'Throttles', dimensionsMap: { FunctionName: functionName }, statistic: 'Sum', ...props,
      }),
    });
    const worker = functionMetrics(importValue('Processing', 'WorkerFunctionName'));
    const cleanup = functionMetrics(importValue('Processing', 'CleanupFunctionName'));
    const db = rds.DatabaseInstance.fromDatabaseInstanceAttributes(this, 'DatabaseView', {
      instanceIdentifier: importValue('Database', 'Identifier'),
      // This required interface field is unused by metrics and never enters the template.
      instanceEndpointAddress: 'unused.invalid', port: 5432, securityGroups: [],
    });
    const alerts = new sns.Topic(this, 'Alerts', { topicName: 'MarathonPhotoDev-Alerts-v1', enforceSSL: true });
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

    for (const [name, value] of Object.entries({ AlertsTopicArn: alerts.topicArn,
      DashboardName: dashboard.dashboardName, AlertApprovalReference: alertApproval.valueAsString,
    })) new CfnOutput(this, name, { value });
  }
}
