import assert from 'node:assert/strict';
import test from 'node:test';
import { hostedProvisioningPolicies } from '../lib/hosted-provisioning';

const scope = {
  account: '000000000000', vpcId: 'vpc-' + '0'.repeat(17),
  privateSubnets: ['subnet-' + '0'.repeat(17), 'subnet-' + '1'.repeat(17)] as [string, string],
  frontendStage: 'stage1' as const, workerAssetKey: 'a'.repeat(64) + '.zip',
};

test('Stage1 CFN identity and boundary allow only GetParameters on the exact bootstrap version', () => {
  for (const account of [scope.account, '111111111111']) {
    const policies = hostedProvisioningPolicies({ ...scope, account });
    const expected = `arn:aws:ssm:us-east-1:${account}:parameter/cdk-bootstrap/hnb659fds/version`;
    for (const statements of [policies.HostingExecutionPolicies.flatMap(p => p.Statement), policies.HostingExecutionBoundary.Statement]) {
      const grants = statements.filter(s => (s.Action as string[]).some(a => a.startsWith('ssm:')));
      assert.equal(grants.length, 1);
      assert.equal(grants[0]!.Effect, 'Allow');
      assert.deepEqual(grants[0]!.Action, ['ssm:GetParameters']);
      assert.equal(grants[0]!.Resource, expected);
      for (const other of [expected + '/child', expected.replace('/version', '/other'),
        expected.replace('hnb659fds', 'otherqualifier'), expected.replace('us-east-1', 'us-west-2')]) {
        assert.notEqual(grants[0]!.Resource, other);
      }
    }
    for (const [name, document] of Object.entries(policies)) {
      if (name !== 'HostingExecutionPolicies' && name !== 'HostingExecutionBoundary')
        assert.doesNotMatch(JSON.stringify(document), /ssm:/);
    }
  }
});

test('bootstrap correction preserves Stage2 output scope and Stage1 managed-policy quotas', () => {
  for (const gatewayIds of [undefined, { apiId: 'a'.repeat(20), vpcLinkId: 'b'.repeat(20) }]) {
    const policies = hostedProvisioningPolicies({ ...scope, gatewayIds });
    assert.ok(JSON.stringify(policies.HostingExecutionBoundary).length <= 6144);
    assert.equal(policies.HostingExecutionPolicies.length, 2);
    for (const shard of policies.HostingExecutionPolicies) assert.ok(JSON.stringify(shard).length <= 6144);
    const deny = policies.HostingExecutionBoundary.Statement.find(s => s.Effect === 'Deny');
    assert.ok(deny?.Action.includes('ecs:RunTask'));
    assert.ok(deny?.Action.includes('iam:AttachRolePolicy'));
  }
  const stage2 = hostedProvisioningPolicies({ ...scope, frontendStage: 'stage2', amplifyAppId: 'dsynthetic',
    gatewayIds: { apiId: 'abcdefghij', vpcLinkId: 'abc123' } });
  assert.doesNotMatch(JSON.stringify(stage2), /ssm:/);
});
