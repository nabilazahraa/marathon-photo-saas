import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { App, Stack } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { NetworkStack } from '../lib/network-stack';
import { DatabaseStack } from '../lib/database-stack';
import { StorageStack } from '../lib/storage-stack';
import { MessagingStack } from '../lib/messaging-stack';
import { ApplicationStack } from '../lib/application-stack';
import { ProcessingStack } from '../lib/processing-stack';
import { MonitoringStack } from '../lib/monitoring-stack';
import { withoutP6058 } from './p6-058-delta';
import { TransitionalConsumerStack } from '../lib/transitional-consumer-stack';
import { exportName } from '../lib/stack-contracts';
import { acceptP3021 } from './p3-021-accepted';
import { acceptP4008 } from './p4-008-accepted';
import { acceptP4012 } from './p4-012-accepted';

type Doc = Record<string, any>;
function seven() {
  const app = new App();
  const Network = new NetworkStack(app), Database = new DatabaseStack(app), Storage = new StorageStack(app), Messaging = new MessagingStack(app);
  // A separate producer-only assembly avoids changing a construct tree after synthesis.
  const expectedApp = new App();
  const expectedNetwork = new NetworkStack(expectedApp), expectedDatabase = new DatabaseStack(expectedApp);
  const expectedStorage = new StorageStack(expectedApp), expectedMessaging = new MessagingStack(expectedApp);
  const before = [expectedNetwork, expectedDatabase, expectedStorage, expectedMessaging].map(s => Template.fromStack(s).toJSON());
  const Application = new ApplicationStack(app), Processing = new ProcessingStack(app), Monitoring = new MonitoringStack(app);
  Database.addStackDependency(Network);
  for (const s of [Database, Storage, Messaging]) Application.addStackDependency(s);
  for (const s of [Network, Database, Storage, Messaging]) Processing.addStackDependency(s);
  for (const s of [Database, Messaging, Processing]) Monitoring.addStackDependency(s);
  return { app, stacks: { Network, Database, Storage, Messaging, Application, Processing, Monitoring }, before };
}
const { app, stacks, before } = seven();
const templates: Record<string, Doc> = Object.fromEntries(Object.entries(stacks).map(([n,s]) => [n, Template.fromStack(s).toJSON()]));
templates.Monitoring = withoutP6058(templates.Monitoring!);
const baseline: Doc = JSON.parse(readFileSync(resolve(__dirname, '../../test/fixtures/ms04-baseline.json'), 'utf8'));
const legacy: Doc = Template.fromStack(new TransitionalConsumerStack(new App(), 'MarathonPhotoDev')).toJSON();
const rows = readFileSync(resolve(__dirname, '../../../docs/architecture/adr/0001-seven-stack-resource-ownership-v1.csv'), 'utf8').trim().split(/\r?\n/).slice(1).map(l => l.split(',').slice(0,4));
const owner = Object.fromEntries(rows.map(([,id,,s]) => [id!, s!.replace('MarathonPhotoDev','')]));
const register = readFileSync(resolve(__dirname, '../../../docs/architecture/adr/0001-seven-stack-exports-v1.csv'), 'utf8').trim().split(/\r?\n/).slice(1).map(l => l.split(','));
const exportsByName: Doc = Object.fromEntries(Object.values(templates).flatMap(t => Object.values(t.Outputs ?? {}).filter((o:any) => o.Export).map((o:any) => [o.Export.Name,o.Value])));
function imports(v:any):string[] {
  if (Array.isArray(v)) return v.flatMap(imports);
  if (!v || typeof v !== 'object') return [];
  return [...(v['Fn::ImportValue'] ? [v['Fn::ImportValue']] : []), ...Object.values(v).flatMap(imports)];
}
function expand(v:any):any {
  if (Array.isArray(v)) return v.map(expand);
  if (!v || typeof v !== 'object') return v;
  if (v['Fn::ImportValue']) { assert.ok(Object.hasOwn(exportsByName,v['Fn::ImportValue'])); return expand(exportsByName[v['Fn::ImportValue']]); }
  return Object.fromEntries(Object.entries(v).map(([k,x]) => [k,expand(x)]));
}
function withoutPath(v:Doc):Doc {
  const x=structuredClone(v);
  if (x.Metadata) { delete x.Metadata['aws:cdk:path']; if (!Object.keys(x.Metadata).length) delete x.Metadata; }
  return x;
}
const union:Doc = Object.assign({},...Object.values(templates).map(t => t.Resources));
const old:Doc = Object.assign({},...['Network','Database','Storage','Messaging'].map(n => templates[n]!.Resources),legacy.Resources);
const graph:Record<string,string[]> = { Network:[], Database:['Network'], Storage:[], Messaging:[], Application:['Database','Messaging','Storage'], Processing:['Database','Messaging','Network','Storage'], Monitoring:['Database','Messaging','Processing'] };

test('MS05 exactly seven native top-level owners reconcile all75 registered baseline resources with no duplicates or new runtime', () => {
  assert.deepEqual(Object.fromEntries(Object.entries(templates).map(([n,t]) => [n,Object.keys(t.Resources).length])), { Network:35,Database:9,Storage:4,Messaging:4,Application:4,Processing:8,Monitoring:11 });
  const ids=Object.values(templates).flatMap(t => Object.keys(t.Resources));
  assert.equal(ids.length,75);assert.equal(new Set(ids).size,75);assert.deepEqual(ids.sort(),Object.keys(baseline.Resources).sort());
  for (const [n,t] of Object.entries(templates)) for (const [id,r] of Object.entries(t.Resources) as [string,Doc][]) {
    assert.equal(owner[id],n,id);assert.equal(r.Type,baseline.Resources[id].Type);
    assert.ok(!r.Type.startsWith('Custom::') && !['AWS::CloudFormation::Stack','AWS::CloudFormation::CustomResource'].includes(r.Type));
  }
  assert.equal(app.synth().stacks.length,7);
  const entry=readFileSync(resolve(__dirname,'../../bin/dev.ts'),'utf8');
  assert.ok(!entry.includes('TransitionalConsumerStack') && !entry.includes('DevStack'));
});

test('MS05 complete resource semantics equal accepted MS04 with physical-name additions, import expansion and the Processing concurrency correction', () => {
  for (const id of Object.keys(union)) {
    const expected=expand(withoutPath(old[id]));
    if (id==='WorkerLogsC1193B08') { assert.equal(expected.Properties.LogGroupName,undefined);expected.Properties.LogGroupName='MarathonPhotoDev-WorkerLogs-v1'; }
    if (id==='Alerts91F83244') { assert.equal(expected.Properties.TopicName,undefined);expected.Properties.TopicName='MarathonPhotoDev-Alerts-v1'; }
    if (id==='WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661') {
      assert.deepEqual(expected.Properties.ScalingConfig,{MaximumConcurrency:2});
      assert.equal(union[id].Properties.Enabled,false);
      assert.equal(Object.hasOwn(union[id].Properties,'ScalingConfig'),false);
      delete expected.Properties.ScalingConfig;
    }
    acceptP3021(id,expected);acceptP4008(id,expected);acceptP4012(id,expected);
    assert.deepEqual(expand(withoutPath(union[id])),expected,id);
  }
  // MS04 tests independently preserve the complete frozen-monolith-to-MS04 comparison.
  assert.equal(Object.keys(old).length,75);
});

test('MS05 all32 exact v1 export values and every current importer match the normative register', () => {
  assert.equal(register.length,32);assert.equal(Object.keys(exportsByName).length,32);
  assert.deepEqual(Object.keys(exportsByName).sort(),register.map(r => r[0]).sort());
  for (const [name, , , contract, importerList] of register) {
    const expected=contract==='literal marathon_photo_dev' ? 'marathon_photo_dev' : (() => { const [id,...a]=contract!.split('.'); return a.join('.')==='Ref' ? {Ref:id} : {'Fn::GetAtt':[id,a.join('.')]}; })();
    assert.deepEqual(exportsByName[name!],expected,name);
    const actual=Object.entries(templates).filter(([,t]) => imports(t).includes(name!)).map(([n]) => n).sort();
    assert.deepEqual(actual,importerList ? importerList.split(';').sort() : [],name);
  }
  assert.throws(() => exportName('Processing','WorkerRoleArn'));
});

test('MS05 rendered imports and assembly dependencies are exactly the eleven-edge acyclic DAG with explicit Network readiness', () => {
  const actual=Object.fromEntries(Object.entries(templates).map(([n,t]) => [n,[...new Set(imports(t).map(i => i.split(':')[1]!))].sort()]));
  assert.deepEqual(actual,graph);assert.equal(Object.values(actual).reduce((n,a) => n+a.length,0),11);
  assert.ok(!actual.Application!.includes('Network'));
  const assembly=app.synth();
  for (const [n,s] of Object.entries(stacks)) {
    assert.deepEqual(s.dependencies.map(d => d.stackName.replace('MarathonPhotoDev','')).sort(),graph[n]);
    const artifact=assembly.getStackArtifact(s.artifactId);
    assert.equal(artifact.requiresBootstrapStackVersion,34);
    assert.match(artifact.cloudFormationExecutionRoleArn!,/cdk-hnb659fds-cfn-exec-role-/);
  }
  const visit=(n:string,active=new Set<string>()):void => { assert.ok(!active.has(n));for (const d of graph[n]!) visit(d,new Set([...active,n])); };
  for (const n of Object.keys(graph)) visit(n);
});

test('MS05 consumers do not back-mutate any producer resources or policies and every local reference resolves', () => {
  ['Network','Database','Storage','Messaging'].forEach((n,i) => assert.deepEqual(templates[n],before[i]));
  for (const [n,t] of Object.entries(templates)) {
    function refs(v:any):void {
      if (Array.isArray(v)) {v.forEach(refs);return;}
      if (!v || typeof v!=='object') return;
      if (v.Ref) assert.ok(v.Ref.startsWith('AWS::') || t.Resources[v.Ref] || t.Parameters?.[v.Ref],`${n}:${v.Ref}`);
      if (v['Fn::GetAtt']) assert.ok(t.Resources[v['Fn::GetAtt'][0]],`${n}:${JSON.stringify(v)}`);
      Object.values(v).forEach(refs);
    }
    refs(t);
  }
  for (const n of ['Application','Processing','Monitoring']) assert.ok(!Object.values(templates[n]!.Resources).some((r:any) => /SecurityGroup|BucketPolicy|QueuePolicy/.test(r.Type)));
});

test('MS05 resolved role paths, names, trust, inline policies and RuntimeBoundary preserve the complete accepted scopes', () => {
  const ids=['DemoApiRole645D9D3A','DemoApiRoleDefaultPolicy5BF8A044','UploadRole66CFAE20','UploadRoleDefaultPolicy918CA478','WorkerRole8DD27D41','WorkerRoleDefaultPolicy1750E153'];
  for (const id of ids) { const expected=expand(withoutPath(old[id]));acceptP3021(id,expected);acceptP4008(id,expected);acceptP4012(id,expected);assert.deepEqual(expand(withoutPath(union[id])),expected,id); }
  for (const [id,name] of [['DemoApiRole645D9D3A','MarathonPhotoDev-DemoApi'],['UploadRole66CFAE20','MarathonPhotoDev-Upload'],['WorkerRole8DD27D41','MarathonPhotoDev-Worker']]) {
    const p=union[id!].Properties;assert.equal(p.RoleName,name);assert.equal(p.Path,'/marathon-photo/dev/');
    assert.deepEqual(p.PermissionsBoundary,baseline.Resources[id!].Properties.PermissionsBoundary);
    for (const partition of ['aws','aws-cn']) for (const account of ['000000000000','111111111111']) {
      const arn=`arn:${partition}:iam::${account}:role${p.Path}${p.RoleName}`;
      assert.equal(arn,`arn:${partition}:iam::${account}:role/marathon-photo/dev/${name}`);
      const boundary=p.PermissionsBoundary['Fn::Join'][1].map((v:any) => typeof v==='string' ? v : v.Ref==='AWS::Partition' ? partition : v.Ref==='AWS::AccountId' ? account : assert.fail('Unexpected boundary token')).join('');
      assert.equal(boundary,`arn:${partition}:iam::${account}:policy/marathon-photo/dev/RuntimeBoundary`);
    }
  }
  for (const id of ids.filter(n => n.includes('DefaultPolicy'))) assert.equal(union[id].Properties.PolicyName,id);
  const worker=JSON.stringify(union.WorkerRoleDefaultPolicy1750E153.Properties.PolicyDocument);
  assert.ok(worker.includes('s3:if-match') && worker.includes('lambda:SourceFunctionArn'));
  assert.ok(!worker.includes('secretsmanager:*') && !worker.includes('rekognition:SearchFaces'));
});

test('MS05 all seven alarms, dashboard and retained private SNS custody match complete baseline monitoring configuration', () => {
  const alarms=(Object.entries(templates.Monitoring!.Resources) as [string,Doc][]).filter(([,r]) => r.Type==='AWS::CloudWatch::Alarm');assert.equal(alarms.length,7);
  for (const [id,r] of alarms) assert.deepEqual(expand(withoutPath(r)),withoutPath(baseline.Resources[id]),id);
  assert.deepEqual(expand(withoutPath(union.Operations993AC38D)),withoutPath(baseline.Resources.Operations993AC38D));
  for (const id of ['Alerts91F83244','AlertsPolicy425C338D','ApprovedAlertSubscription']) {
    assert.equal(union[id].DeletionPolicy,'Retain');assert.equal(union[id].UpdateReplacePolicy,'Retain');
  }
  assert.equal(union.Alerts91F83244.Properties.TopicName,'MarathonPhotoDev-Alerts-v1');
  for (const n of ['ApprovedAlertEmail','AlertDestinationApproval']) assert.deepEqual(templates.Monitoring!.Parameters[n],baseline.Parameters[n]);
  assert.equal(templates.Monitoring!.Parameters.ApprovedAlertEmail.NoEcho,true);
  assert.equal(templates.Monitoring!.Parameters.ApprovedAlertEmail.Default,undefined);
  assert.equal(union.ApprovedAlertSubscription.Properties.Endpoint.Ref,'ApprovedAlertEmail');
  for (const n of ['Application','Processing']) assert.equal(templates[n]!.Parameters.ApprovedAlertEmail,undefined);
});

test('MS05 disabled runtime, complete worker environments and scoped cleanup scheduling survive ownership extraction', () => {
  for (const id of ['Worker11F36D0F','UploadCleanup938E33F2']) {
    assert.equal(union[id].Properties.ReservedConcurrentExecutions,0);
    assert.deepEqual(expand(union[id].Properties.Environment),expand(legacy.Resources[id].Properties.Environment));
  }
  assert.equal(union.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled,false);
  assert.equal(union.UploadCleanupSchedule66CEE25C.Properties.State,'DISABLED');
  assert.deepEqual(templates.Processing!.Parameters.CleanupOrganizationId,baseline.Parameters.CleanupOrganizationId);
  assert.deepEqual(templates.Processing!.Parameters.CleanupEventId,baseline.Parameters.CleanupEventId);
  assert.equal(union.WorkerLogsC1193B08.Properties.LogGroupName,'MarathonPhotoDev-WorkerLogs-v1');
  assert.equal(union.WorkerLogsC1193B08.Properties.RetentionInDays,7);
});

test('MS05 supplied asset and bootstrap evidence never authorize activation; missing prerequisites also reject', () => {
  assert.throws(() => new ProcessingStack(new App(),'MarathonPhotoDevProcessing',{enableWorker:true}),/requires a P3-005 asset/);
  const props={workerAsset:resolve(__dirname,'../../test/fixtures/worker'),bootstrapEvidence:'synthetic-test-evidence',enableWorker:false};
  const t=Template.fromStack(new ProcessingStack(new App(),'MarathonPhotoDevProcessing',props)).toJSON();
  assert.equal(Object.keys(t.Resources).length,8);
  for (const id of ['Worker11F36D0F','UploadCleanup938E33F2']) assert.equal(t.Resources[id].Properties.ReservedConcurrentExecutions,0);
  assert.equal(t.Resources.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled,false);
  assert.equal(t.Resources.UploadCleanupSchedule66CEE25C.Properties.State,'DISABLED');
  assert.throws(() => new ProcessingStack(new App(),'MarathonPhotoDevProcessing',{...props,enableWorker:true}),/MS-05 does not permit worker activation/);
  assert.throws(() => new ProcessingStack(new App(),'MarathonPhotoDevProcessing',{workerAsset:' '}));
});

test('MS05 all seven templates release only the transition prohibition, preserving identity/region/bootstrap guards and safe outputs', () => {
  for (const [n,t] of Object.entries(templates)) {
    assert.deepEqual(t.Rules.DevelopmentDeploymentOnly,baseline.Rules.DevelopmentDeploymentOnly);
    assert.equal(Object.hasOwn(t.Rules, 'MS04TransitionalDeploymentProhibited'), false);
    assert.deepEqual(t.Rules.CheckBootstrapVersion.Assertions[0].Assert['Fn::Not'][0]['Fn::Contains'][0],Array.from({length:33},(_,i) => String(i+1)));
    const outputs=JSON.stringify(t.Outputs??{});assert.ok(!outputs.includes('SecretString') && !outputs.includes('{{resolve:') && !outputs.includes('unused.invalid'),n);
    assert.ok(!outputs.includes('DatabaseSecret'));
  }
  for (const C of [ApplicationStack,ProcessingStack,MonitoringStack]) {
    assert.throws(() => new C(new App(),'CDKToolkit'));
    assert.throws(() => new C(new App(),undefined,{env:{region:'us-west-2'}}));
  }
  assert.equal(Object.keys(templates.Processing!.Outputs).filter(k => templates.Processing!.Outputs[k].Export).length,2);
});

test('MS05 C1 exact allow and explicit deny reject foreign account/region/rule/bus and wildcard sources', () => {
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
    const rule = templates.Processing!.Resources.UploadCleanupSchedule66CEE25C.Properties;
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
    function permits(policy: Doc[], principal: string, source: string | undefined, tls: boolean, action: string, resource: string): boolean {
      const matched = policy.filter(statement => {
        const who = statement.Principal.Service ?? statement.Principal.AWS;
        if (who !== '*' && who !== principal) return false;
        if (statement.Action !== action && statement.Action !== 'sqs:*') return false;
        if (scalar(statement.Resource) !== resource) return false;
        for (const [op, entries] of Object.entries(statement.Condition ?? {})) for (const [key, value] of Object.entries(entries as Doc)) {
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
