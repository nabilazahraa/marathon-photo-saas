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
    // P6-058: the hosted API and website belong to other stacks that export nothing. The operator
    // reads these three identifiers from the account (docs/runbooks/operations.md, section 6).
    const apiId = new CfnParameter(this, 'HostedApiId', { type: 'String', allowedPattern: '[a-z0-9]{10}',
      description: 'ID of the HTTP API marathon-photo-dev-api, for its CloudWatch metrics.' });
    const loadBalancer = new CfnParameter(this, 'HostedApiLoadBalancer', { type: 'String',
      allowedPattern: 'app/marathon-photo-dev-api/[0-9a-f]{16}',
      description: 'Full name of the API load balancer: the part of its ARN after loadbalancer/.' });
    const targetGroup = new CfnParameter(this, 'HostedApiTargetGroup', { type: 'String',
      allowedPattern: 'targetgroup/marathon-photo-dev-api/[0-9a-f]{16}',
      description: 'Full name of the API target group: the last part of its ARN, from targetgroup/.' });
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
    // P6-058: is fotosho.co down, failing or slow? Thresholds come from 14 days of live metrics
    // (tasks/P6-058.yaml). These also email when the problem is over.
    const siteAlarm = (name: string, alarmDescription: string, metric: cloudwatch.IMetric, threshold: number,
      options: Partial<cloudwatch.AlarmProps> = {}): void => {
      const item = new cloudwatch.Alarm(this, name, {
        alarmName: `marathon-photo-dev-${name}`, alarmDescription, metric, threshold, evaluationPeriods: 1,
        comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING, ...options,
      });
      item.addAlarmAction(new actions.SnsAction(alerts));
      item.addOkAction(new actions.SnsAction(alerts));
    };
    const metric = (namespace: string, metricName: string, dimensionsMap: Record<string, string>, statistic: string, period = Duration.minutes(5)) =>
      new cloudwatch.Metric({ namespace, metricName, dimensionsMap, statistic, period });
    const api = { ApiId: apiId.valueAsString };
    const web = { AppName: 'marathon-photo-dev-web', EnvironmentName: 'production' };
    // One bad request in a quiet five minutes must not alarm, so "slow" needs two of three periods.
    const sustained = { evaluationPeriods: 3, datapointsToAlarm: 2 };
    // The load balancer checks /health/ready itself, so this one works without any visitors.
    // No data means no running copy is registered, which is an outage too.
    siteAlarm('ApiDown', 'fotosho.co is down: no working copy of the API for 3 minutes. Runners cannot sign in, see photos or pay.',
      metric('AWS/ApplicationELB', 'HealthyHostCount', { LoadBalancer: loadBalancer.valueAsString, TargetGroup: targetGroup.valueAsString },
        'Minimum', Duration.minutes(1)), 1,
      { comparisonOperator: cloudwatch.ComparisonOperator.LESS_THAN_THRESHOLD, evaluationPeriods: 3,
        treatMissingData: cloudwatch.TreatMissingData.BREACHING });
    siteAlarm('ApiErrors', 'fotosho.co is failing: the API answered 3 or more requests with a server error within 5 minutes.',
      metric('AWS/ApiGateway', '5xx', api, 'Sum'), 3);
    siteAlarm('ApiSlow', 'fotosho.co is slow: the slowest 5% of API requests took 2 seconds or more in 2 of the last 3 five-minute periods.',
      metric('AWS/ApiGateway', 'Latency', api, 'p95'), 2000, sustained);
    siteAlarm('WebsiteErrors', 'fotosho.co is failing: 3 or more website pages or files ended in a server error within 5 minutes.',
      metric('AWS/AmplifyGen3', 'Web5xxErrors', web, 'Sum'), 3);
    siteAlarm('WebsiteSlow', 'fotosho.co is slow: the slowest 5% of website requests took 5 seconds or more in 2 of the last 3 five-minute periods.',
      metric('AWS/AmplifyGen3', 'WebLatency', web, 'p95'), 5000, sustained);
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
