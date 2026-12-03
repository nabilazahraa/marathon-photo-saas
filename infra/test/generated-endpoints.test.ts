import assert from 'node:assert/strict';
import test from 'node:test';
import { App } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { HostedRuntimeStack } from '../lib/hosted-runtime-stack';
import { HostedSecurityAmendment } from '../lib/hosted-security';
import { HostedWebSessionsStack } from '../lib/hosted-web-sessions';
import { hostedProvisioningPolicies } from '../lib/hosted-provisioning';
import { LOCAL_DASHBOARD_ORIGIN, runtimeOriginInputs } from '../lib/runtime-origin';

test('Stage1 generated HTTPS edge forwards all paths through a private link and internal ALB', () => {
  const template = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  const resources = Object.values(template.Resources) as any[];
  const one = (type: string) => resources.find(r => r.Type === type).Properties;
  assert.equal(template.Parameters.ApiCertificateArn, undefined);
  assert.equal(template.Parameters.AlbPublicSubnetIds, undefined);
  assert.equal(template.Parameters.AmplifyAppId, undefined);
  assert.deepEqual(template.Parameters.DashboardOrigin.AllowedValues, [LOCAL_DASHBOARD_ORIGIN]);
  assert.equal(one('AWS::ElasticLoadBalancingV2::LoadBalancer').Scheme, 'internal');
  const listener = one('AWS::ElasticLoadBalancingV2::Listener');
  assert.equal(listener.Protocol, 'HTTP');
  assert.equal(listener.Port, 80);
  assert.equal(listener.Certificates, undefined);
  const link = one('AWS::ApiGatewayV2::VpcLink');
  assert.deepEqual(link.SubnetIds, one('AWS::ElasticLoadBalancingV2::LoadBalancer').Subnets);
  assert.match(JSON.stringify(link.SubnetIds), /WorkerSubnet[12]Id/);
  const api = one('AWS::ApiGatewayV2::Api');
  assert.equal(api.ProtocolType, 'HTTP');
  assert.equal(api.DisableExecuteApiEndpoint, false);
  assert.deepEqual(api.CorsConfiguration.AllowOrigins, [{ Ref: 'DashboardOrigin' }]);
  assert.equal(api.CorsConfiguration.AllowCredentials, undefined);
  const integration = one('AWS::ApiGatewayV2::Integration');
  assert.equal(integration.IntegrationType, 'HTTP_PROXY');
  assert.equal(integration.IntegrationMethod, 'ANY');
  assert.equal(integration.ConnectionType, 'VPC_LINK');
  assert.equal(integration.PayloadFormatVersion, '1.0');
  assert.equal(integration.TimeoutInMillis, 30000);
  assert.deepEqual(integration.RequestParameters, { 'overwrite:path': '$request.path' });
  assert.equal(integration.CredentialsArn, undefined);
  assert.equal(one('AWS::ApiGatewayV2::Route').RouteKey, '$default');
  assert.equal(one('AWS::ApiGatewayV2::Stage').StageName, '$default');
  assert.equal(one('AWS::ECS::Service').NetworkConfiguration.AwsvpcConfiguration.AssignPublicIp, 'DISABLED');
  assert.ok(template.Outputs.ApiEndpoint);
  assert.doesNotMatch(JSON.stringify(template.Rules), /LOCAL_ONLY/);
  assert.ok(!resources.some(r => /DomainName|Certificate|DynamoDB|Lambda::Function/.test(r.Type)));
});

test('edge security groups allow only link to ALB80 and ALB to task8000', () => {
  const template = Template.fromStack(new HostedRuntimeStack(new App())).toJSON();
  const resources = Object.values(template.Resources) as any[];
  const groups = resources.filter(r => r.Type === 'AWS::EC2::SecurityGroup').map(r => r.Properties);
  assert.equal(groups.length, 3);
  for (const group of groups) assert.equal(group.SecurityGroupIngress, undefined);
  const ingress = resources.filter(r => r.Type === 'AWS::EC2::SecurityGroupIngress').map(r => r.Properties);
  assert.deepEqual(ingress.map(r => r.FromPort).sort((a, b) => a - b), [80, 8000]);
  for (const rule of ingress) {
    assert.ok(rule.SourceSecurityGroupId);
    assert.equal(rule.CidrIp, undefined);
  }
  assert.doesNotMatch(JSON.stringify(groups), /0\.0\.0\.0\/0/);
});

test('foundation phase exposes generated IDs without routes or running API tasks', () => {
  const template = Template.fromStack(new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { gatewayPhase: 'foundation' })).toJSON();
  const types = Object.values(template.Resources).map((r: any) => r.Type);
  assert.ok(types.includes('AWS::ApiGatewayV2::Api'));
  assert.ok(types.includes('AWS::ApiGatewayV2::VpcLink'));
  for (const type of ['Integration', 'Route', 'Stage']) assert.ok(!types.includes('AWS::ApiGatewayV2::' + type));
  assert.deepEqual(template.Parameters.ApiDesiredCount.AllowedValues, ['0']);
  assert.ok(template.Outputs.HttpApiId && template.Outputs.VpcLinkId);
});

test('Stage1 omits session boundaries; Stage2 retains the existing Amplify shared sessions', () => {
  const stage1 = Template.fromStack(new HostedSecurityAmendment(new App(), { webSessions: false })).toJSON();
  assert.equal(Object.keys(stage1.Resources).length, 2);
  assert.doesNotMatch(JSON.stringify(stage1), /WebSession|DynamoDB|AmplifyAppId/);
  const stage2 = Template.fromStack(new HostedRuntimeStack(new App(), 'MarathonPhotoDevHostedRuntime', { frontendStage: 'stage2' })).toJSON();
  assert.equal(stage2.Parameters.DashboardOrigin.Default, undefined);
  assert.ok(new RegExp(stage2.Parameters.DashboardOrigin.AllowedPattern).test('https://main.dsynthetic.amplifyapp.com'));
  const sessions = Template.fromStack(new HostedWebSessionsStack(new App())).toJSON();
  assert.ok(sessions.Parameters.AmplifyAppId);
  assert.ok(Object.values(sessions.Resources).some((r: any) => r.Type === 'AWS::DynamoDB::Table'));
});

test('Stage1 uses precisely localhost3000 for API origin and direct S3 multipart CORS', () => {
  const inputs = runtimeOriginInputs(LOCAL_DASHBOARD_ORIGIN, 'stage1');
  assert.deepEqual(inputs.HostedParameters, [{ ParameterKey: 'DashboardOrigin', ParameterValue: LOCAL_DASHBOARD_ORIGIN }]);
  assert.deepEqual(inputs.StorageParameters, [{ ParameterKey: 'UploadOrigin', ParameterValue: LOCAL_DASHBOARD_ORIGIN }]);
  assert.deepEqual(inputs.CorsConfiguration.CORSRules[0], {
    ID: 'BrowserPartUploads', AllowedOrigins: [LOCAL_DASHBOARD_ORIGIN], AllowedMethods: ['PUT'],
    AllowedHeaders: ['x-amz-checksum-sha256'], ExposeHeaders: ['ETag'], MaxAgeSeconds: 600,
  });
  for (const value of ['http://localhost:3001', 'http://127.0.0.1:3000', 'http://localhost:3000/', 'https://main.dsynthetic.amplifyapp.com'])
    assert.throws(() => runtimeOriginInputs(value, 'stage1'));
});

test('Stage1 IAM needs no Amplify identity and grants children only after generated ID pinning', () => {
  const scope = { account: '000000000000', vpcId: 'vpc-00000000',
    privateSubnets: ['subnet-00000000', 'subnet-11111111'] as [string, string], workerAssetKey: 'a'.repeat(64) + '.zip' };
  const foundation = hostedProvisioningPolicies(scope);
  assert.equal(foundation.AmplifyComputeBinding, undefined);
  const statements = foundation.HostingExecutionPolicies.flatMap(p => p.Statement);
  assert.doesNotMatch(JSON.stringify(statements), /dynamodb:|kms:|WebSession|amplify:/);
  assert.ok(!statements.some(s => s.Sid === 'ExactGatewayChildren'));
  const ids = { apiId: 'abcdefghij', vpcLinkId: 'abc123' };
  for (const frontendStage of ['stage1', 'stage2'] as const) {
    for (const gatewayIds of [undefined, ids]) {
      const policies = hostedProvisioningPolicies({ ...scope, frontendStage, gatewayIds,
        ...(frontendStage === 'stage2' ? { amplifyAppId: 'dsynthetic' } : {}) });
      assert.ok(JSON.stringify(policies.HostingExecutionBoundary).length <= 6144);
      for (const shard of policies.HostingExecutionPolicies) assert.ok(JSON.stringify(shard).length <= 6144);
      const all = policies.HostingExecutionPolicies.flatMap(p => p.Statement);
      assert.doesNotMatch(JSON.stringify(all.filter(s => s.Effect === 'Allow')), /\/apis\/\*\/|execute-api:|iam:CreateServiceLinkedRole|AdministratorAccess/);
      const deny = all.find(s => s.Sid === 'DenyUnpinnedGatewayChildren');
      if (!gatewayIds) {
        assert.ok(deny);
        assert.equal(deny.Effect, 'Deny');
        assert.deepEqual(deny.Action, ['apigateway:*']);
        assert.deepEqual(deny.Resource, ['arn:aws:apigateway:us-east-1::/apis/*/*', 'arn:aws:apigateway:us-east-1::/vpclinks/*/*']);
        // IAM wildcards cross '/', including stages with directly matching tags.
        const matches = (pattern: string, resource: string) => new RegExp('^' + pattern.split('*').map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.*') + '$').test(resource);
        const resources = deny.Resource as string[];
        for (const child of ['apis/otherapi/stages/$default', 'apis/abcdefghij/routes', 'apis/abcdefghij/integrations/x', 'vpclinks/abc123/child'])
          assert.ok(resources.some(r => matches(r, 'arn:aws:apigateway:us-east-1::/' + child)));
        for (const root of ['apis', 'apis/' + ids.apiId, 'vpclinks', 'vpclinks/' + ids.vpcLinkId])
          assert.ok(!resources.some(r => matches(r, 'arn:aws:apigateway:us-east-1::/' + root)));
      } else assert.equal(deny, undefined);
      const child = all.find(s => s.Sid === 'ExactGatewayChildren');
      if (gatewayIds) {
        assert.ok(child);
        assert.ok((child.Resource as string[]).every(r => r.startsWith('arn:aws:apigateway:us-east-1::/apis/abcdefghij/')));
      }
    }
  }
  assert.throws(() => hostedProvisioningPolicies({ ...scope, gatewayIds: { apiId: '*', vpcLinkId: 'abc123' } }));
  assert.throws(() => hostedProvisioningPolicies({ ...scope, frontendStage: 'stage2' }));
  assert.equal(foundation.GatewayServiceLinkedRole.Statement[0]!.Resource,
    'arn:aws:iam::000000000000:role/aws-service-role/ops.apigateway.amazonaws.com/AWSServiceRoleForAPIGateway');
});
