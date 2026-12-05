import assert from 'node:assert/strict';
import test from 'node:test';
import { gen3ProvisioningPolicies } from '../lib/gen3-provisioning';

test('frontend deployment roles keep Stage1 untouched, enforce fixed boundaries and no runtime data privileges', () => {
  const p = gen3ProvisioningPolicies('000000000000', 'arn:aws:iam::000000000000:user/synthetic');
  for (const [name, value] of Object.entries(p)) {
    if (!name.endsWith('Trust')) assert.ok(JSON.stringify(value).length <= 6144, name);
    assert.doesNotMatch(JSON.stringify(value), /HostedExecution|PowerUserAccess|AdministratorAccess/);
  }
  const execution = p.Gen3ExecutionPermissions.Statement as any[];
  const permits = execution.filter(s => s.Effect === 'Allow');
  assert.equal(permits.some(s => s.Action.includes('iam:CreatePolicyVersion')), false);
  assert.equal(permits.some(s => s.Action.includes('iam:PutRolePermissionsBoundary')), false);
  const creators = permits.filter(s => s.Action.includes('iam:CreateRole'));
  assert.equal(creators.length, 2);
  for (const s of creators) assert.match(s.Condition.StringEquals['iam:PermissionsBoundary'], /Gen3(Web|Preview)Boundary$/);
  assert.deepEqual(p.Gen3ExecutionBoundary, p.Gen3ExecutionPermissions);
  const runtime = p.Gen3WebBoundary.Statement as any[];
  const cache = runtime.find(s => s.Sid === 'ProductionCacheOnly');
  assert.deepEqual(cache.Action, ['amplifygen3:ResetCache', 'amplifygen3:StartCacheRevalidation']);
  assert.match(cache.Resource, /app\/marathon-photo-dev-web\/environment\/production\/deployment\/\*$/);
  const operator = p.Gen3Operator.Statement as any[];
  assert.ok(operator.some(s => s.Effect === 'Deny' && s.Action.includes('amplifygen3:CreateApp')));
  assert.ok(operator.some(s => s.Effect === 'Deny' && s.Action.includes('iam:CreateRole')));
  assert.deepEqual(p.Gen3DeployBoundary, p.Gen3Operator);
  assert.throws(() => gen3ProvisioningPolicies('*'));
  assert.throws(() => gen3ProvisioningPolicies('000000000000', 'arn:aws:iam::111111111111:user/synthetic'));
  assert.equal(gen3ProvisioningPolicies('000000000000').Gen3DeployTrust, undefined);
});
