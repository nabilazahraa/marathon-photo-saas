import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createHash } from 'node:crypto';
import { App, Stack } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { NetworkStack } from '../lib/network-stack';
import { DatabaseStack } from '../lib/database-stack';
import { StorageStack } from '../lib/storage-stack';
import { MessagingStack } from '../lib/messaging-stack';
import { TransitionalConsumerStack } from '../lib/transitional-consumer-stack';
import { exportName, producerKeys } from '../lib/stack-contracts';
import { acceptP6002 } from './p6-002-accepted';

type Document = Record<string, any>;
const app = new App();
const network = new NetworkStack(app), database = new DatabaseStack(app), storage = new StorageStack(app), messaging = new MessagingStack(app);
database.addStackDependency(network);
const consumer = new TransitionalConsumerStack(app, 'MarathonPhotoDev');
for (const stack of [network, database, storage, messaging]) consumer.addStackDependency(stack);
const stacks: Record<string, Stack> = { Network: network, Database: database, Storage: storage, Messaging: messaging, Transitional: consumer };
const templates: Record<string, Document> = Object.fromEntries(Object.entries(stacks).map(([key, stack]) => [key, Template.fromStack(stack).toJSON()]));
const baseline: Document = JSON.parse(readFileSync(resolve(__dirname, '../../test/fixtures/ms04-baseline.json'), 'utf8'));
const rows = readFileSync(resolve(__dirname, '../../../docs/architecture/adr/0001-seven-stack-resource-ownership-v1.csv'), 'utf8')
  .trim().split(/\r?\n/).slice(1).map(line => line.split(',').slice(0, 4));
const owner = Object.fromEntries(rows.map(([, id, , stack]) => [id!, stack!.replace('MarathonPhotoDev', '')]));
const ownerKey = (id: string): string => ['Network', 'Database', 'Storage', 'Messaging'].includes(owner[id]!) ? owner[id]! : 'Transitional';
const exportsByName = Object.fromEntries(Object.values(templates).flatMap(t => Object.values(t.Outputs ?? {})
  .filter((o: any) => o.Export).map((o: any) => [o.Export.Name, o.Value])));
const stable = (v: any): any => Array.isArray(v) ? v.map(stable) : v && typeof v === 'object'
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, stable(v[k])])) : v;
const canonical = (v: any): string => createHash('sha256').update(JSON.stringify(stable(v))).digest('hex');
function imports(v: any): string[] {
  if (Array.isArray(v)) return v.flatMap(imports);
  if (!v || typeof v !== 'object') return [];
  return [...(v['Fn::ImportValue'] ? [v['Fn::ImportValue']] : []), ...Object.values(v).flatMap(imports)];
}
function expand(v: any): any {
  if (Array.isArray(v)) return v.map(expand);
  if (!v || typeof v !== 'object') return v;
  if (Object.keys(v).length === 1 && v['Fn::ImportValue']) {
    assert.ok(Object.hasOwn(exportsByName, v['Fn::ImportValue']), 'Every import must resolve to an actual v1 output');
    return expand(exportsByName[v['Fn::ImportValue']]);
  }
  return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, expand(x)]));
}
function withoutPath(resource: Document): Document {
  const copy = structuredClone(resource);
  if (copy.Metadata) {
    delete copy.Metadata['aws:cdk:path'];
    if (!Object.keys(copy.Metadata).length) delete copy.Metadata;
  }
  return copy;
}
function expectedResource(id: string): Document {
  const expected = withoutPath(baseline.Resources[id]);
  const p = expected.Properties;
  // Only these approved physical-name properties differ. No security-property normalization.
  if (id === 'Originals63BA965B') p.BucketName = { 'Fn::Sub': 'marathonphotodev-originals-${AWS::AccountId}-us-east-1-v1' };
  if (id === 'Previews34B4C4F9') p.BucketName = { 'Fn::Sub': 'marathonphotodev-previews-${AWS::AccountId}-us-east-1-v1' };
  if (id === 'ProcessingDeadLetter7ECE3777') p.QueueName = 'MarathonPhotoDev-ProcessingDeadLetter-v1';
  if (id === 'DatabaseB269D8BB') p.DBInstanceIdentifier = 'marathonphotodev-database-v1';
  acceptP6002(id, expected);
  if (id === 'DatabaseSubnetGroup7D60F180') p.DBSubnetGroupName = 'marathonphotodev-subnets-v1';
  if (id === 'DatabaseParameters4609B2CF') p.DBParameterGroupName = 'marathonphotodev-postgres17-v1';
  if (id === 'ProcessingDeadLetterPolicy1EE9E753') {
    const statements = p.PolicyDocument.Statement;
    for (const [sid, op] of [['AllowEventRuleMarathonPhotoDevUploadCleanupScheduleAC19AB70', 'ArnEquals'], ['DenyDirectDeadLetterSend', 'ArnNotEquals']]) {
      const statement = statements.find((s: any) => s.Sid === sid);
      assert.deepEqual(statement.Condition[op!]['aws:SourceArn'], { 'Fn::GetAtt': ['UploadCleanupSchedule66CEE25C', 'Arn'] });
      statement.Condition[op!]['aws:SourceArn'] = { 'Fn::Sub': 'arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup' };
    }
  }
  if (ownerKey(id) === 'Transitional' && expected.DependsOn) {
    expected.DependsOn = expected.DependsOn.filter((target: string) => owner[target] !== 'Network');
    if (!expected.DependsOn.length) delete expected.DependsOn;
  }
  return expected;
}

test('MS04 frozen75 baseline and normative owner register prove52 producers plus23 transitional consumers', () => {
  assert.equal(canonical(baseline), '5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491');
  assert.equal(rows.length, 75);
  assert.deepEqual(Object.fromEntries(Object.entries(templates).map(([k, t]) => [k, Object.keys(t.Resources).length])),
    { Network: 35, Database: 9, Storage: 4, Messaging: 4, Transitional: 23 });
  const ids = Object.values(templates).flatMap(t => Object.keys(t.Resources));
  assert.equal(new Set(ids).size, 75);
  assert.deepEqual(ids.sort(), Object.keys(baseline.Resources).sort());
  for (const [key, template] of Object.entries(templates)) for (const [id, resource] of Object.entries(template.Resources)) {
    assert.equal(ownerKey(id), key, id);
    assert.equal((resource as Document).Type, baseline.Resources[id].Type);
    assert.ok(!['AWS::CloudFormation::Stack', 'AWS::CloudFormation::CustomResource'].includes((resource as Document).Type));
    assert.ok(!(resource as Document).Type.startsWith('Custom::'));
  }
});

test('MS04 every resource preserves its complete security properties and retention after only explicit reviewed deltas', () => {
  for (const id of Object.keys(baseline.Resources)) {
    assert.deepEqual(expand(withoutPath(templates[ownerKey(id)]!.Resources[id])), expectedResource(id), id);
  }
});

test('MS04 exports match all30 exact producer names and normative values; secret values are never exported', () => {
  const register = readFileSync(resolve(__dirname, '../../../docs/architecture/adr/0001-seven-stack-exports-v1.csv'), 'utf8')
    .trim().split(/\r?\n/).slice(1).map(line => line.split(','));
  const producerRows = register.filter(r => r[1] !== 'Processing');
  assert.equal(producerRows.length, 30);
  assert.deepEqual(Object.keys(exportsByName).sort(), producerRows.map(r => r[0]).sort());
  for (const [name, , , contract] of producerRows) {
    const value = exportsByName[name!];
    if (contract === 'literal marathon_photo_dev') assert.equal(value, 'marathon_photo_dev');
    else {
      const [id, ...attr] = contract!.split('.');
      const expected = attr.join('.') === 'Ref' ? { Ref: id } : { 'Fn::GetAtt': [id, attr.join('.')] };
      assert.deepEqual(value, expected, name);
    }
  }
  assert.ok(!JSON.stringify(exportsByName).includes('SecretString'));
  assert.ok(!JSON.stringify(exportsByName).includes('DatabaseSecret'));
  for (const p of Object.keys(producerKeys) as (keyof typeof producerKeys)[]) for (const key of producerKeys[p]) assert.ok(exportsByName[exportName(p, key)]);
  assert.throws(() => exportName('Network', 'Unapproved'));
});

test('MS04 dependency graph and rendered imports are acyclic with no producer mutation from consumers', () => {
  const actual = Object.fromEntries(Object.entries(templates).map(([key, t]) => [key, [...new Set(imports(t).map(n => n.split(':')[1]))].sort()]));
  assert.deepEqual(actual, { Network: [], Database: ['Network'], Storage: [], Messaging: [], Transitional: ['Database', 'Messaging', 'Network', 'Storage'] });
  const databaseImports = [...new Set(imports(templates.Database))].sort();
  assert.deepEqual(databaseImports, ['DatabaseSecurityGroupId', 'DatabaseSubnet1Id', 'DatabaseSubnet2Id'].map(k => exportName('Network', k)).sort());
  assert.ok(database.dependencies.includes(network));
  for (const producer of [network, database, storage, messaging]) assert.ok(consumer.dependencies.includes(producer));
  assert.equal(Object.values(templates.Transitional!.Resources).filter((r: any) => /SecurityGroup|BucketPolicy|QueuePolicy/.test(r.Type)).length, 0);
  const visit = (name: string, active = new Set<string>()): void => {
    assert.ok(!active.has(name), 'acyclic graph');
    for (const parent of (actual as Record<string, string[]>)[name] ?? []) visit(parent, new Set([...active, name]));
  };
  for (const key of Object.keys(actual)) visit(key);
});

test('MS04 ordered six subnets, paired AZ exports, isolated database, NAT and all SG rules remain Network-owned', () => {
  const r = templates.Network!.Resources;
  const subnetIds = ['NetworkegressSubnet1SubnetDD9141E9', 'NetworkegressSubnet2Subnet5FB97FE1',
    'NetworkworkerSubnet1SubnetF4DF6598', 'NetworkworkerSubnet2SubnetF1BCAEE3',
    'NetworkdatabaseSubnet1SubnetE06A12D6', 'NetworkdatabaseSubnet2Subnet71245F70'];
  subnetIds.forEach((id, i) => {
    assert.equal(r[id].Properties.CidrBlock, `10.42.${i}.0/24`);
    assert.deepEqual(r[id].Properties.AvailabilityZone, { 'Fn::Select': [i % 2, { 'Fn::GetAZs': '' }] });
  });
  for (const kind of ['Worker', 'Database']) for (const n of [1, 2]) {
    const id = exportsByName[exportName('Network', `${kind}Subnet${n}Id`)].Ref;
    assert.deepEqual(exportsByName[exportName('Network', `${kind}Subnet${n}Az`)], { 'Fn::GetAtt': [id, 'AvailabilityZone'] });
    assert.deepEqual(r[id].Properties.AvailabilityZone, { 'Fn::Select': [n - 1, { 'Fn::GetAZs': '' }] });
  }
  assert.equal(Object.values(r).filter((v: any) => v.Type === 'AWS::EC2::NatGateway').length, 1);
  assert.equal(Object.values(r).filter((v: any) => v.Type === 'AWS::EC2::EIP').length, 1);
  assert.equal(Object.values(r).filter((v: any) => v.Type === 'AWS::EC2::SecurityGroup').length, 3);
  assert.equal(Object.values(r).filter((v: any) => /SecurityGroup(Ingress|Egress)/.test(v.Type)).length, 4);
  assert.ok(!Object.keys(r).some(id => /databaseSubnet.*DefaultRoute/.test(id)));
});

test('MS04 retained database secrets, encrypted private PostgreSQL17.11 and Snapshot protections are exact', () => {
  const r = templates.Database!.Resources, db = r.DatabaseB269D8BB;
  assert.equal(db.Properties.EngineVersion, '17.11');
  assert.equal(db.Properties.DeletionProtection, true);
  assert.equal(db.Properties.PubliclyAccessible, false);
  assert.equal(db.Properties.StorageEncrypted, true);
  assert.equal(db.Properties.DeleteAutomatedBackups, false);
  assert.equal(db.DeletionPolicy, 'Snapshot'); assert.equal(db.UpdateReplacePolicy, 'Snapshot');
  const secrets = Object.values(r).filter((v: any) => v.Type === 'AWS::SecretsManager::Secret') as Document[];
  assert.equal(secrets.length, 5); assert.equal(new Set(secrets.map(v => v.Properties.Name)).size, 5);
  for (const v of [...secrets, r.DatabaseSecretAttachmentE5D1B020]) {
    assert.equal(v.DeletionPolicy, 'Retain'); assert.equal(v.UpdateReplacePolicy, 'Retain');
  }
});

test('MS04 bucket and queue policies retain their own TLS/redrive protection and exact CORS controls', () => {
  for (const key of ['Storage', 'Messaging']) for (const resource of Object.values(templates[key]!.Resources) as Document[]) {
    assert.equal(resource.DeletionPolicy, 'Retain'); assert.equal(resource.UpdateReplacePolicy, 'Retain');
  }
  const s = templates.Storage!.Resources;
  assert.equal(s.Previews34B4C4F9.Properties.CorsConfiguration, undefined);
  assert.equal(s.Originals63BA965B.Properties.NotificationConfiguration, undefined);
  assert.deepEqual(s.Originals63BA965B.Properties.CorsConfiguration, baseline.Resources.Originals63BA965B.Properties.CorsConfiguration);
  assert.deepEqual(templates.Storage!.Parameters.UploadOrigin, baseline.Parameters.UploadOrigin);
  assert.deepEqual(templates.Storage!.Conditions, baseline.Conditions);
  const r = templates.Messaging!.Resources;
  assert.equal(r.Processing8219A923.Properties.SqsManagedSseEnabled, true);
  assert.equal(r.Processing8219A923.Properties.VisibilityTimeout, 720);
  assert.equal(r.Processing8219A923.Properties.MessageRetentionPeriod, 345600);
  assert.equal(r.ProcessingDeadLetter7ECE3777.Properties.MessageRetentionPeriod, 1209600);
  assert.deepEqual(r.ProcessingDeadLetter7ECE3777.Properties.RedriveAllowPolicy, baseline.Resources.ProcessingDeadLetter7ECE3777.Properties.RedriveAllowPolicy);
});

test('MS04 C1 exact allow and explicit deny reject foreign account/region/rule/bus and wildcard sources', () => {
  const statements = templates.Messaging!.Resources.ProcessingDeadLetterPolicy1EE9E753.Properties.PolicyDocument.Statement;
  const allow = statements.find((s: any) => s.Effect === 'Allow');
  const deny = statements.find((s: any) => s.Sid === 'DenyDirectDeadLetterSend');
  const expression: string = allow.Condition.ArnEquals['aws:SourceArn']['Fn::Sub'];
  assert.equal(expression, 'arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup');
  assert.deepEqual(deny.Condition.ArnNotEquals['aws:SourceArn'], allow.Condition.ArnEquals['aws:SourceArn']);
  assert.deepEqual(allow.Principal, { Service: 'events.amazonaws.com' });
  assert.equal(deny.Effect, 'Deny'); assert.deepEqual(deny.Principal, { AWS: '*' });
  for (const partition of ['aws', 'aws-cn']) for (const account of ['000000000000', '111111111111']) {
    const arn: string = expression.replace('${AWS::Partition}', partition).replace('${AWS::AccountId}', account);
    const rule = templates.Transitional!.Resources.UploadCleanupSchedule66CEE25C.Properties;
    assert.equal(rule.Name, 'marathon-photo-dev-upload-cleanup'); assert.equal(rule.EventBusName, undefined);
    assert.equal(arn, `arn:${partition}:events:us-east-1:${account}:rule/${rule.Name}`);
    const sources = [arn, arn.replace(account, '222222222222'), arn.replace('us-east-1', 'us-west-2'), arn+'-other',
      arn.replace('rule/', 'rule/other-bus/'), arn.replace('rule/', 'rule/default/'), arn+'/*', '*', undefined,
      arn.replace(`arn:${partition}:`, partition === 'aws' ? 'arn:aws-cn:' : 'arn:aws:')];
    const queueArn = `arn:${partition}:sqs:us-east-1:${account}:MarathonPhotoDev-ProcessingDeadLetter-v1`;
    const scalar = (v: any): any => {
      if (v?.['Fn::Sub']) return v['Fn::Sub'].replace('${AWS::Partition}', partition).replace('${AWS::AccountId}', account);
      if (v?.['Fn::GetAtt']?.[0] === 'UploadCleanupSchedule66CEE25C') return arn;
      if (v?.['Fn::GetAtt']?.[0] === 'ProcessingDeadLetter7ECE3777') return queueArn;
      return v;
    };
    // Focused resource-policy evaluator: actual conditions/principals/actions/resources,
    // explicit-deny precedence, and the full original policy as an independent comparator.
    function permits(policy: Document[], principal: string, source: string | undefined, tls: boolean, action: string, resource: string): boolean {
      const matched = policy.filter(statement => {
        const who = statement.Principal.Service ?? statement.Principal.AWS;
        if (who !== '*' && who !== principal) return false;
        if (statement.Action !== action && statement.Action !== 'sqs:*') return false;
        if (scalar(statement.Resource) !== resource) return false;
        for (const [op, entries] of Object.entries(statement.Condition ?? {})) for (const [key, value] of Object.entries(entries as Document)) {
          if (op === 'Bool') { assert.equal(key, 'aws:SecureTransport'); if (String(tls) !== value) return false; }
          else if (op === 'ArnEquals') { assert.equal(key, 'aws:SourceArn'); if (source !== scalar(value)) return false; }
          else if (op === 'ArnNotEquals') { assert.equal(key, 'aws:SourceArn'); if (source === scalar(value)) return false; }
          else assert.fail('Unsupported condition in focused C1 policy evaluator');
        }
        return true;
      });
      return !matched.some(s => s.Effect === 'Deny') && matched.some(s => s.Effect === 'Allow');
    }
    for (const [i, source] of sources.entries()) for (const principal of ['events.amazonaws.com', 'lambda.amazonaws.com', 'synthetic-runtime-role'])
      for (const tls of [true, false]) for (const action of ['sqs:SendMessage', 'sqs:ReceiveMessage']) for (const resource of [queueArn, queueArn+'-other']) {
        const expected = i === 0 && principal === 'events.amazonaws.com' && tls && action === 'sqs:SendMessage' && resource === queueArn;
        assert.equal(permits(statements, principal, source, tls, action, resource), expected);
        assert.equal(permits(statements, principal, source, tls, action, resource),
          permits(baseline.Resources.ProcessingDeadLetterPolicy1EE9E753.Properties.PolicyDocument.Statement, principal, source, tls, action, resource),
          'C1 must preserve the complete baseline resource-policy decision');
      }
  }
});

test('MS04 workers, event mapping and cleanup schedule cannot be activated in the transition', () => {
  const r = templates.Transitional!.Resources;
  for (const id of ['Worker11F36D0F', 'UploadCleanup938E33F2']) assert.equal(r[id].Properties.ReservedConcurrentExecutions, 0);
  assert.equal(r.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled, false);
  assert.equal(r.UploadCleanupSchedule66CEE25C.Properties.State, 'DISABLED');
  assert.throws(() => new TransitionalConsumerStack(new App(), 'MarathonPhotoDev', { enableWorker: true }));
});

test('MS04 all stacks enforce names/account/region, required tags, bootstrap34 and legacy-only deployment prohibition', () => {
  for (const [key, t] of Object.entries(templates)) {
    assert.equal(t.Parameters.ApprovedDevAccount.AllowedPattern, '[0-9]{12}');
    assert.deepEqual(t.Rules.DevelopmentDeploymentOnly, baseline.Rules.DevelopmentDeploymentOnly);
    assert.deepEqual(t.Rules.CheckBootstrapVersion.Assertions[0].Assert['Fn::Not'][0]['Fn::Contains'][0],
      Array.from({ length: 33 }, (_, i) => String(i + 1)));
    if (key === 'Transitional') assert.deepEqual(t.Rules.MS04TransitionalDeploymentProhibited.Assertions[0].Assert, { 'Fn::Equals': ['MS04_LOCAL_ONLY', 'DEPLOYMENT_PROHIBITED'] });
    else assert.equal(Object.hasOwn(t.Rules, 'MS04TransitionalDeploymentProhibited'), false);
    assert.equal(stacks[key]!.stackName, key === 'Transitional' ? 'MarathonPhotoDev' : 'MarathonPhotoDev'+key);
  }
  assert.throws(() => new NetworkStack(new App(), 'MarathonPhotoDevNetwork', { env: { region: 'us-west-2' } }));
  assert.throws(() => new NetworkStack(new App(), 'Unrelated'));
  assert.throws(() => new NetworkStack(new App(), 'MarathonPhotoDevDatabase'));
  assert.throws(() => new StorageStack(new App(), 'MarathonPhotoDevStorage', { stackName: 'CDKToolkit' }));
  const assembly = app.synth();
  for (const stack of assembly.stacks) {
    assert.equal(stack.requiresBootstrapStackVersion, 34);
    assert.match(stack.cloudFormationExecutionRoleArn!, /cdk-hnb659fds-cfn-exec-role-/);
  }
});

test('MS04 a supplied reviewed asset/evidence cannot activate either transitional worker or scheduling', () => {
  const props = { workerAsset: resolve(__dirname, '../../test/fixtures/worker'), bootstrapEvidence: 'synthetic-test-evidence', enableWorker: false };
  const t = Template.fromStack(new TransitionalConsumerStack(new App(), 'MarathonPhotoDev', props)).toJSON();
  assert.equal(Object.keys(t.Resources).length, 23);
  for (const id of ['Worker11F36D0F', 'UploadCleanup938E33F2']) assert.equal(t.Resources[id].Properties.ReservedConcurrentExecutions, 0);
  assert.equal(t.Resources.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled, false);
  assert.equal(t.Resources.UploadCleanupSchedule66CEE25C.Properties.State, 'DISABLED');
  assert.throws(() => new TransitionalConsumerStack(new App(), 'MarathonPhotoDev', { ...props, enableWorker: true }));
});
