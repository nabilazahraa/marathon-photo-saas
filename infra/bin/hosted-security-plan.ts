import { App, Stack } from 'aws-cdk-lib';
import { securityPolicies } from '../lib/bootstrap-plan';
import { hostedBoundaryStatements } from '../lib/hosted-security';
const stack = new Stack(new App(), 'OfflineHostedPolicyPlan');
const stage = process.argv[2] ?? 'stage1';
if (!['stage1', 'stage2'].includes(stage)) throw new Error('Invalid hosting stage');
// CloudFormation policy fragments, never directly executable IAM API input.
const policies = Object.fromEntries(Object.entries(hostedBoundaryStatements(stack, { webSessions: stage === 'stage2' }))
  .map(([name, statements]) => [name, stack.resolve({
    Version: '2012-10-17', Statement: statements.map(statement => statement.toStatementJson()),
  })]));
process.stdout.write(JSON.stringify({
  Format: 'cloudformation-policy-fragments',
  RuntimeBoundary: securityPolicies({ hostedRuntime: true }).RuntimeBoundary,
  ...policies,
}, null, 2) + '\n');
