import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { MonitoringStack } from '../lib/monitoring-stack';

const template = Template.fromStack(new MonitoringStack(new App())).toJSON();
const alarms = Object.fromEntries(Object.values(template.Resources as Record<string, any>)
  .filter(r => r.Type === 'AWS::CloudWatch::Alarm')
  .map(r => [r.Properties.AlarmName.replace('marathon-photo-dev-', ''), r.Properties]));
const topic = [{ Ref: 'Alerts91F83244' }];
const api = [{ Name: 'ApiId', Value: { Ref: 'HostedApiId' } }];
const web = [{ Name: 'AppName', Value: 'marathon-photo-dev-web' }, { Name: 'EnvironmentName', Value: 'production' }];
const atLeast = 'GreaterThanOrEqualToThreshold';

test('P6-058 the five site alarms measure the right thing and email on failure and recovery', () => {
  const expected: Record<string, object> = {
    ApiDown: { Namespace: 'AWS/ApplicationELB', MetricName: 'HealthyHostCount', Statistic: 'Minimum', Period: 60,
      Dimensions: [{ Name: 'LoadBalancer', Value: { Ref: 'HostedApiLoadBalancer' } }, { Name: 'TargetGroup', Value: { Ref: 'HostedApiTargetGroup' } }],
      ComparisonOperator: 'LessThanThreshold', Threshold: 1, EvaluationPeriods: 3, TreatMissingData: 'breaching' },
    ApiErrors: { Namespace: 'AWS/ApiGateway', MetricName: '5xx', Statistic: 'Sum', Period: 300, Dimensions: api,
      ComparisonOperator: atLeast, Threshold: 3, EvaluationPeriods: 1, TreatMissingData: 'notBreaching' },
    ApiSlow: { Namespace: 'AWS/ApiGateway', MetricName: 'Latency', ExtendedStatistic: 'p95', Period: 300, Dimensions: api,
      ComparisonOperator: atLeast, Threshold: 2000, EvaluationPeriods: 3, DatapointsToAlarm: 2, TreatMissingData: 'notBreaching' },
    WebsiteErrors: { Namespace: 'AWS/AmplifyGen3', MetricName: 'Web5xxErrors', Statistic: 'Sum', Period: 300, Dimensions: web,
      ComparisonOperator: atLeast, Threshold: 3, EvaluationPeriods: 1, TreatMissingData: 'notBreaching' },
    WebsiteSlow: { Namespace: 'AWS/AmplifyGen3', MetricName: 'WebLatency', ExtendedStatistic: 'p95', Period: 300, Dimensions: web,
      ComparisonOperator: atLeast, Threshold: 5000, EvaluationPeriods: 3, DatapointsToAlarm: 2, TreatMissingData: 'notBreaching' },
  };
  assert.equal(Object.keys(alarms).length, 12);
  for (const [name, properties] of Object.entries(expected)) {
    const { AlarmName, AlarmDescription, Tags, ...actual } = alarms[name];
    assert.deepEqual(actual, { ...properties, AlarmActions: topic, OKActions: topic }, name);
    assert.match(AlarmDescription, /^fotosho\.co is (down|failing|slow): /);
  }
});

test('P6-058 the operator must supply the API identifiers, and only for the development API', () => {
  for (const [name, good, bad] of [
    ['HostedApiId', 'abcde12345', 'https://abcde12345'],
    ['HostedApiLoadBalancer', 'app/marathon-photo-dev-api/0123456789abcdef', 'app/other/0123456789abcdef'],
    ['HostedApiTargetGroup', 'targetgroup/marathon-photo-dev-api/0123456789abcdef', 'marathon-photo-dev-api'],
  ] as const) {
    const parameter = template.Parameters[name];
    assert.equal(parameter.Default, undefined, name);
    const pattern = new RegExp(`^(?:${parameter.AllowedPattern})$`);
    assert.ok(pattern.test(good), name);
    assert.ok(!pattern.test(bad), name);
  }
});
