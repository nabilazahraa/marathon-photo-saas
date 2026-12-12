import assert from 'node:assert/strict';
import { test } from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { verify, loadCached, reconcile, contracts, exportTransition, statefulAcceptance, acyclic, root } from './ms06-integration-model';
import { decision, conditions, glob, resolver } from './ms06-authorization';

const actual=loadCached(),result=verify();
test('MS06 actual entry-point assembly reconciles all75 complete resources to frozen monolith and accepted MS05',()=>{
  assert.equal(result.resource.mapping.length,75);assert.equal(result.resource.total,75);assert.equal(Object.keys(actual.templates).length,7);
  assert.ok(result.resource.mapping.every((r:any)=>r.baseline_logical_id===r.candidate_logical_id&&r.complete_semantic_verdict==='PASS'));
});
test('MS06 complete semantics reject changes to trust boundaries denies encryption retention routes database runtime and monitoring',()=>{
  const edits:[string,string,(r:any)=>void][]=[
    ['Processing','WorkerRole8DD27D41',r=>r.Properties.PermissionsBoundary='wrong'],
    ['Application','DemoApiRole645D9D3A',r=>r.Properties.AssumeRolePolicyDocument.Statement[0].Principal={AWS:'*'}],
    ['Processing','WorkerRoleDefaultPolicy1750E153',r=>r.Properties.PolicyDocument.Statement.find((s:any)=>s.Effect==='Deny').Effect='Allow'],
    ['Database','DatabaseB269D8BB',r=>r.Properties.EngineVersion='18.0'],['Database','DatabaseB269D8BB',r=>r.Properties.DeletionProtection=false],
    ['Storage','Originals63BA965B',r=>r.Properties.BucketEncryption={}],['Storage','Originals63BA965B',r=>r.DeletionPolicy='Delete'],
    ['Network','Network1C6012B5',r=>r.Properties.CidrBlock='10.43.0.0/16'],
    ['Messaging','Processing8219A923',r=>r.Properties.RedrivePolicy.maxReceiveCount=1],
    ['Processing','Worker11F36D0F',r=>r.Properties.Environment.Variables.MARATHON_BIOMETRICS_ENABLED='true'],
    ['Monitoring','WorkerErrorsDD2E3D24',r=>r.Properties.Threshold=999],
    ['Processing','WorkerLogsC1193B08',r=>r.Metadata={...r.Metadata,unapproved:'security-relevant'}],
  ];
  for(const [owner,id,edit] of edits){const x=structuredClone(actual.templates);edit(x[owner].Resources[id]);assert.throws(()=>reconcile(x),owner+':'+id);}
});
test('MS06 ownership census rejects duplicate missing nested unauthorized and wrongly owned resources',()=>{
  for(const edit of [(x:any)=>x.Application.Resources.Duplicate=structuredClone(x.Processing.Resources.Worker11F36D0F),
    (x:any)=>delete x.Database.Resources.DatabaseB269D8BB,(x:any)=>x.Application.Resources.DemoApiRole645D9D3A.Type='AWS::CloudFormation::Stack',
    (x:any)=>{x.Application.Resources.Worker11F36D0F=x.Processing.Resources.Worker11F36D0F;delete x.Processing.Resources.Worker11F36D0F;},
    (x:any)=>x.Legacy=structuredClone(x.Application)]){const x=structuredClone(actual.templates);edit(x);assert.throws(()=>reconcile(x));}
});
test('MS06 actual exports importers assembly dependencies and paired subnet AZs satisfy exact32 and eleven-edge DAG',()=>{
  assert.equal(result.contracts.export_count,32);assert.equal(result.contracts.edge_count,11);assert.equal(result.contracts.Network_to_Application,false);
  const x=structuredClone(actual.templates);x.Application.Outputs.Invalid={Value:{'Fn::ImportValue':'MarathonPhotoDev:Network:v1:VpcId'}};assert.throws(()=>contracts(x,actual.manifest));
  const m=structuredClone(actual.manifest);m.artifacts.MarathonPhotoDevProcessing.dependencies=m.artifacts.MarathonPhotoDevProcessing.dependencies.filter((n:string)=>n!=='MarathonPhotoDevNetwork');assert.throws(()=>contracts(actual.templates,m));
});
test('MS06 retained C1 actual final policy and cleanup rule reproduce960 decisions including956 negatives',()=>{
  assert.equal(result.C1.case_count,960);assert.equal(result.C1.positive,4);assert.equal(result.C1.negative,956);assert.deepEqual(result.C1.discrepancies,[]);
});
test('MS06 final v1 authorization matrix executes preserved1029 scopes accepted987 tag vectors and new both-layer cases',()=>{
  const a=result.authorization;assert.equal(a.historical1029_reexecuted,1029);assert.equal(a.accepted987_tagging_reexecuted,987);// P3-021: +4 cases (Worker variant DeleteObject from a foreign account or wrong region, both denied);
  // Worker DeleteObject on previews/* and thumbnails/* now allowed in both layers; other roles still denied.
  // P4-008: +16 both-layer cases (Worker face collection lifecycle allowed on marathon-* collections in us-east-1,
  // denied on other collections and regions; Worker SearchFaces and non-integrated DemoApi face calls denied).
  // P4-012: +4 both-layer cases (Worker DetectLabels allowed in us-east-1, denied in another region;
  // DemoApi and Upload denied).
  assert.equal(a.case_count,4491);
  assert.equal(a.cases_with_explicit_both_layer_expectations,3462);assert.equal(a.actual_final_layer_case_count,4393);
  assert.equal(a.cases.filter((c:any)=>c.group==='p4012-worker-person-labels'&&c.actual_effective==='ALLOW').length,1);
  assert.ok(a.cases.filter((c:any)=>c.group.startsWith('p4012-')&&c.group!=='p4012-worker-person-labels').every((c:any)=>c.actual_effective==='DENY'));
  assert.equal(a.cases.filter((c:any)=>c.group==='p4008-worker-face-collection'&&c.actual_effective==='ALLOW').length,4);
  assert.ok(a.cases.filter((c:any)=>c.group.startsWith('p4008-')&&c.group!=='p4008-worker-face-collection').every((c:any)=>c.actual_effective==='DENY'));
  for(const path of ['previews','thumbnails'])for(const role of ['Worker','DemoApi','Upload']){
    const c=a.cases.find((x:any)=>x.group==='runtime-storage-identity-boundary'&&x.role===role&&x.action==='s3:DeleteObject'&&x.resource.endsWith('-previews-000000000000-us-east-1-v1/'+path+'/SYNTHETIC_FIXTURE'));
    assert.equal(c.actual_effective,role==='Worker'?'ALLOW':'DENY',role+' '+path);}assert.equal(a.controlled_tagging_ablation_case_count,98);assert.deepEqual(a.discrepancies,[]);assert.equal(a.case_count,a.positive+a.negative);
  for(const group of ['seven-stack-positive','protected-and-legacy','both-PassRole-hops','WorkerMappingTagging','RootRecoveryPolicyReads','DashboardTagging-and-lifecycle','runtime-storage-foreign-account','execution-explicit-denies'])assert.ok(a.cases.some((c:any)=>c.group===group),group);
});
test('MS06 evaluator denies override allows independently in either layer and unknown constructs fail closed',()=>{
  const allow={Effect:'Allow',Action:['iam:*'],Resource:'*'},deny={Effect:'Deny',Action:['iam:CreateRole'],Resource:'*'};
  assert.equal(decision([allow,deny],'IAM:CreateRole','*').decision,'EXPLICIT_DENY');assert.equal(decision([deny,allow],'iam:CreateRole','*').allowed,false);
  assert.equal(decision([], 'iam:CreateRole','*').allowed,false);
  assert.throws(()=>decision([{...allow,Condition:{Unexpected:{key:'value'}}}],'iam:CreateRole','*'));
  assert.throws(()=>decision([{...allow,NotResource:'*'}],'iam:CreateRole','*'));
  assert.equal(conditions({StringEquals:{'aws:RequestedRegion':'us-east-1'}},{}),false);
  assert.equal(conditions({StringEquals:{'aws:RequestedRegion':'us-east-1'}},{'AWS:REQUESTEDREGION':'us-east-1'}),true);
  assert.equal(conditions({'ForAllValues:ArnEquals':{target:'exact'},Null:{target:'false'}},{}),false);
  assert.equal(conditions({'ForAllValues:ArnEquals':{target:'exact'},Null:{target:'false'}},{target:['exact','other']}),false);
  assert.equal(glob('secret-??????','secret-Ab12Cd'),true);assert.equal(glob('secret-??????','secret-Ab12Cdx'),false);
});
test('MS06 matrix preserves exact trust paths both PassRole constraints explicit denies and actual attachment layers',()=>{
  assert.ok(result.authorization.trust_case_count>50);assert.ok(result.authorization.trust_cases.every((c:any)=>!c.discrepancy));
  const rows=result.authorization.cases;assert.ok(rows.some((c:any)=>c.group==='function-origin-ENI-explicit-deny'&&c.identity.decision==='EXPLICIT_DENY'&&c.boundary.allowed));
  assert.ok(rows.some((c:any)=>c.group==='runtime-storage-foreign-account'&&c.identity.allowed&&!c.boundary.allowed));
  assert.ok(rows.some((c:any)=>c.group==='accepted-execution-prefix-broader-than-v1-not-account-bound'&&c.actual_effective==='ALLOW'));
});
test('MS06 quota accounting resolves actual managed inline trust and attachment documents without quota assumptions',()=>{
  assert.equal(result.quotas.policies.DeploymentBoundary.resolved_characters,4974);assert.equal(result.quotas.policies.DeploymentBoundary.remaining,1170);
  assert.equal(result.quotas.policies.ExecutionBoundary.resolved_characters,5977);assert.equal(result.quotas.policies.ExecutionBoundary.remaining,167);
  assert.equal(result.quotas.attachments.CloudFormationExecutionRole.identity_managed_policies,3);assert.equal(result.quotas.account_specific_quotas,'NOT_QUERIED_OFFLINE');
});
test('MS06 additive export lifecycle accepts v2 coexistence sequential migration and released-v1 retirement while rejecting unsafe variants',()=>{
  const rows=result.version_scenarios;assert.ok(rows.length>=12);assert.ok(rows.every((c:any)=>c.verdict==='PASS'));
  assert.ok(rows.some((c:any)=>c.id==='retire-v1-after-prior-state-released-imports'&&c.actual==='ACCEPT'));
  assert.throws(()=>acyclic({Network:['Processing'],Processing:['Network']}));
  assert.throws(()=>exportTransition(actual.templates,actual.templates,{account:'111111111111',region:'us-east-1'}));
});
test('MS06 stateful model rejects replacement deletion weakened retention snapshots collisions ownership conflicts and producer changes',()=>{
  const rows=result.stateful_scenarios;assert.ok(rows.length>50);assert.ok(rows.every((c:any)=>c.verdict==='PASS'));
  const x=structuredClone(actual.templates);x.Database.Resources.DatabaseSecretAttachmentE5D1B020.Properties.TargetId='replacement';assert.throws(()=>statefulAcceptance(actual.templates,x));
  assert.ok(rows.some((c:any)=>c.id==='snapshot-lifecycle-unknown-remains-blocked'&&c.actual==='REJECT'));
});
test('MS06 unknown intrinsic or policy fixture input never becomes invented authorization context',()=>{
  const f=resolver(actual.templates);assert.throws(()=>f({'Fn::GetAtt':['UnknownResource','Arn']}));assert.throws(()=>f({'Fn::Sub':'${UNKNOWN_VALUE}'}));assert.throws(()=>f({'Fn::ImportValue':'MarathonPhotoDev:Database:v1:Missing'}));
  assert.ok(result.authorization.limits.some((s:string)=>s.includes('UNKNOWN')));
});
test('MS06 actual entry point rejects activation before construction despite synthetic reviewed asset evidence',()=>{
  const dir=mkdtempSync(join(tmpdir(),'marathon-ms06-disabled-'));const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!/^(AWS_|CDK_)/i.test(k)));
  Object.assign(env,{AWS_CONFIG_FILE:join(dir,'absent-config'),AWS_SHARED_CREDENTIALS_FILE:join(dir,'absent-credentials'),AWS_EC2_METADATA_DISABLED:'true',CDK_OUTDIR:dir,CDK_DISABLE_CLI_TELEMETRY:'1',CDK_CONTEXT_JSON:JSON.stringify({enableWorker:'true',workerAsset:resolve(root,'infra/test/fixtures/worker'),bootstrapEvidence:'synthetic-ms06-evidence'})});
  const p=spawnSync(process.execPath,[resolve(__dirname,'../bin/dev.js')],{cwd:resolve(root,'infra'),env,encoding:'utf8'});assert.equal(p.status,1);assert.match(p.stderr,/MS-05 does not permit worker activation/);
});
