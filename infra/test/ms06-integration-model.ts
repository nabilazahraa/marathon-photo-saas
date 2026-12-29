import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { acceptP3021, foundationWithoutP3021, P3021_SCHEDULE, P3021_WORKER_POLICY, withoutP3021 } from './p3-021-accepted';
import { acceptP4008, foundationWithoutP4008, P4008_SCHEDULE, P4008_WORKER_POLICY, withoutP4008 } from './p4-008-accepted';
import { acceptP4012, foundationWithoutP4012, P4012_WORKER_POLICY, withoutP4012 } from './p4-012-accepted';
import { withoutP6058 } from './p6-058-delta';
import { acceptP6060, P6060_DATABASE, withoutP6060 } from './p6-060-accepted';
import { resolve, join } from 'node:path';
import { tmpdir } from 'node:os';
import { spawnSync } from 'node:child_process';
import { bootstrapPlan } from '../lib/bootstrap-plan';
import { authorizationMatrix } from './ms06-authorization';

export type Doc = Record<string, any>;
export const root = resolve(__dirname, '../../..');
export const read = (path: string): any => JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''));
export const stable = (v: any): any => Array.isArray(v) ? v.map(stable) : v && typeof v === 'object'
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, stable(v[k])])) : v;
export const digest = (v: any): string => createHash('sha256').update(JSON.stringify(stable(v))).digest('hex');
export const counts: Doc = { Network:35, Database:9, Storage:4, Messaging:4, Application:4, Processing:8, Monitoring:11 };
export const graph: Record<string, string[]> = { Network:[], Database:['Network'], Storage:[], Messaging:[], Application:['Database','Messaging','Storage'], Processing:['Database','Messaging','Network','Storage'], Monitoring:['Database','Messaging','Processing'] };
const prefix = 'MarathonPhotoDev';
export const imports = (v: any): string[] => Array.isArray(v) ? v.flatMap(imports) : v && typeof v === 'object'
  ? [...(v['Fn::ImportValue'] ? [v['Fn::ImportValue']] : []), ...Object.values(v).flatMap(imports)] : [];
export function csv(path: string): string[][] {
  return readFileSync(path, 'utf8').trim().split(/\r?\n/).slice(1).map(line => {
    const cells: string[] = []; let text = '', quoted = false;
    for (let i=0;i<line.length;i++) { const c=line[i]; if(c==='"') { if(quoted && line[i+1]==='"'){text+='"';i++;}else quoted=!quoted; }
      else if(c===','&&!quoted){cells.push(text);text='';}else text+=c; }
    assert.ok(!quoted); cells.push(text); return cells;
  });
}
export function loadAssembly(directory?: string): { templates: Doc; manifest: Doc } {
  if (!directory) {
    directory = mkdtempSync(join(tmpdir(), 'marathon-ms06-'));
    const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(AWS_|CDK_)/i.test(k)));
    Object.assign(env, { AWS_CONFIG_FILE:join(directory,'absent-config'), AWS_SHARED_CREDENTIALS_FILE:join(directory,'absent-credentials'), AWS_EC2_METADATA_DISABLED:'true',
      CDK_DISABLE_CLI_TELEMETRY:'1', CDK_CLI_TELEMETRY:'false', CDK_OUTDIR:directory,
      // The accepted MS05 assembly predates the P6-001 live Processing configuration (bin/dev.ts).
      CDK_CONTEXT_JSON:JSON.stringify({'@aws-cdk/core:checkSecretUsage':true,'aws:cdk:enable-path-metadata':true,'p6001LiveRelease':'false'}) });
    const p=spawnSync(process.execPath,[resolve(__dirname,'../bin/dev.js')],{cwd:resolve(root,'infra'),env,encoding:'utf8'});
    if(p.stderr) process.stderr.write(p.stderr);
    assert.equal(p.status,0,p.stderr); assert.equal(p.error,undefined);
  }
  const manifest=read(join(directory,'manifest.json'));
  const names=readdirSync(directory).filter(n=>n.endsWith('.template.json'));
  const templates=Object.fromEntries(names.map(n=>[n.replace(prefix,'').replace('.template.json',''),read(join(directory!,n))]));
  templates.Monitoring=withoutP6058(templates.Monitoring);
  return {templates,manifest};
}
export function catalog(templates: Doc): Doc {
  const values: Doc={};
  for(const [owner,t] of Object.entries(templates) as [string,Doc][]) for(const o of Object.values(t.Outputs??{}) as Doc[]) if(o.Export) {
    const name=o.Export.Name;assert.equal(typeof name,'string');assert.ok(!Object.hasOwn(values,name),'duplicate export');
    values[name]={owner,value:o.Value};
  }
  return values;
}
export function expand(v: any, ex: Doc): any {
  if(Array.isArray(v))return v.map(x=>expand(x,ex));
  if(!v||typeof v!=='object')return v;
  if(v['Fn::ImportValue']) {assert.deepEqual(Object.keys(v),['Fn::ImportValue']);assert.ok(ex[v['Fn::ImportValue']],'unresolved import');return expand(ex[v['Fn::ImportValue']].value,ex);}
  return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,expand(x,ex)]));
}
function stripPath(v: Doc): Doc {
  const x=structuredClone(v);if(x.Metadata){delete x.Metadata['aws:cdk:path'];if(!Object.keys(x.Metadata).length)delete x.Metadata;}return x;
}
export function rawDiff(a: any,b: any,path=''): Doc[] {
  if(JSON.stringify(stable(a))===JSON.stringify(stable(b)))return [];
  if(a && b && !Array.isArray(a) && !Array.isArray(b) && typeof a==='object' && typeof b==='object')
    return [...new Set([...Object.keys(a),...Object.keys(b)])].sort().flatMap(k=>rawDiff(a[k],b[k],path+'/'+k));
  if(Array.isArray(a)&&Array.isArray(b)&&a.length===b.length)return a.flatMap((x,i)=>rawDiff(x,b[i],path+'/'+i));
  return [{path,before:a===undefined?{absent:true}:a,after:b===undefined?{absent:true}:b}];
}
const names: Doc={
  Originals63BA965B:['BucketName',{'Fn::Sub':'marathonphotodev-originals-${AWS::AccountId}-us-east-1-v1'}],
  Previews34B4C4F9:['BucketName',{'Fn::Sub':'marathonphotodev-previews-${AWS::AccountId}-us-east-1-v1'}],
  ProcessingDeadLetter7ECE3777:['QueueName','MarathonPhotoDev-ProcessingDeadLetter-v1'],
  DatabaseB269D8BB:['DBInstanceIdentifier','marathonphotodev-database-v1'],DatabaseSubnetGroup7D60F180:['DBSubnetGroupName','marathonphotodev-subnets-v1'],
  DatabaseParameters4609B2CF:['DBParameterGroupName','marathonphotodev-postgres17-v1'],WorkerLogsC1193B08:['LogGroupName','MarathonPhotoDev-WorkerLogs-v1'],Alerts91F83244:['TopicName','MarathonPhotoDev-Alerts-v1'],
};
export function reconcile(templates: Doc): Doc {
  assert.deepEqual(Object.keys(templates).sort(),Object.keys(counts).sort());
  const baseline=read(join(root,'infra/test/fixtures/ms04-baseline.json'));
  assert.equal(digest(baseline),'5b0c520208c0c76a4a626d95b7a85c1b20c88fec6217b40dd9d6437f19ede491');
  const rows=csv(join(root,'docs/architecture/adr/0001-seven-stack-resource-ownership-v1.csv'));
  assert.equal(rows.length,75);const owners=Object.fromEntries(rows.map(r=>[r[1]!,r[3]!.replace(prefix,'')]));assert.equal(Object.keys(owners).length,75);
  const ex=catalog(templates), union:Doc={}, mapping:Doc[]=[];
  for(const [owner,t] of Object.entries(templates) as [string,Doc][]) {
    assert.equal(Object.keys(t.Resources).length,counts[owner]);
    for(const [id,r] of Object.entries(t.Resources) as [string,Doc][]) {
      assert.ok(!union[id],'duplicate ownership');assert.equal(owners[id],owner);union[id]=r;
      assert.equal(r.Type,rows.find(row=>row[1]===id)![2]!);assert.ok(!['AWS::CloudFormation::Stack','AWS::CloudFormation::CustomResource'].includes(r.Type)&&!r.Type.startsWith('Custom::'));
    }
  }
  assert.deepEqual(Object.keys(union).sort(),Object.keys(baseline.Resources).sort());
  const accepted=read(join(root,'docs/exec-plans/p3-002-ms05/resource-reconciliation.json'));
  for(const [id,r] of Object.entries(union) as [string,Doc][]) {
    const expected=stripPath(baseline.Resources[id]),allowances:string[]=[];
    if(names[id]){const [key,value]=names[id];assert.equal(expected.Properties[key],undefined);expected.Properties[key]=value;allowances.push('Exact ADR physical name '+key);}
    if(id==='ProcessingDeadLetterPolicy1EE9E753') {
      for(const [sid,op] of [['AllowEventRuleMarathonPhotoDevUploadCleanupScheduleAC19AB70','ArnEquals'],['DenyDirectDeadLetterSend','ArnNotEquals']]) {
        const s=expected.Properties.PolicyDocument.Statement.find((s:Doc)=>s.Sid===sid);
        assert.deepEqual(s.Condition[op!]['aws:SourceArn'],{'Fn::GetAtt':['UploadCleanupSchedule66CEE25C','Arn']});
        s.Condition[op!]['aws:SourceArn']={'Fn::Sub':'arn:${AWS::Partition}:events:us-east-1:${AWS::AccountId}:rule/marathon-photo-dev-upload-cleanup'};
      }allowances.push('Exactly two reviewed C1 substitutions');
    }
    if(['Worker11F36D0F','UploadCleanup938E33F2','WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661'].includes(id)) {
      const network=(expected.DependsOn as string[]).filter(x=>owners[x]==='Network');
      assert.deepEqual(network,['NetworkworkerSubnet1DefaultRouteD04A10A4','NetworkworkerSubnet1RouteTableAssociationA3061155','NetworkworkerSubnet2DefaultRouteD90B188F','NetworkworkerSubnet2RouteTableAssociation488C1BFD']);
      expected.DependsOn=expected.DependsOn.filter((x:string)=>!network.includes(x));if(!expected.DependsOn.length)delete expected.DependsOn;
      allowances.push('Exact four Network local readiness references replaced by explicit Network assembly dependency');
    }
    if(id==='WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661'){
      assert.deepEqual(expected.Properties.ScalingConfig,{MaximumConcurrency:2});
      assert.equal(r.Properties.Enabled,false);
      assert.equal(Object.hasOwn(r.Properties,'ScalingConfig'),false);
      delete expected.Properties.ScalingConfig;
      allowances.push('Remove incompatible SQS maximum concurrency from disabled zero-concurrency worker');
    }
    const p3021=acceptP3021(id,expected);allowances.push(...p3021);const p4008=acceptP4008(id,expected);allowances.push(...p4008);const p4012=acceptP4012(id,expected);allowances.push(...p4012);allowances.push(...acceptP6060(id,expected));
    assert.deepEqual(expand(stripPath(r),ex),expected,'complete semantic mismatch '+id);
    const prior=accepted.mapping.find((x:Doc)=>x.baseline_logical_id===id);assert.ok(prior);
    // Exact accepted complete-template hashes below bind the complete MS05 resource objects.
    mapping.push({baseline_logical_id:id,candidate_logical_id:id,type:r.Type,owner:owners[id],complete_semantic_verdict:'PASS',approved_original_allowances:allowances,raw_differences_from_original:rawDiff(baseline.Resources[id],r).map(d=>{let justification:string;
      if(d.path==='/Metadata/aws:cdk:path')justification='CDK ownership path metadata only';
      else if(names[id]&&d.path==='/Properties/'+names[id][0])justification='Exact reviewed ADR physical name';
      else if(d.path==='/DependsOn')justification='Exact validated four-reference Network readiness conversion';
      else if(id==='WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661' && d.path==='/Properties/ScalingConfig'){
        assert.deepEqual(d.before,{MaximumConcurrency:2});
        assert.deepEqual(d.after,{absent:true});
        justification='Remove incompatible maximum concurrency while preserving disabled runtime';
      }
      else if(p3021.length&&(d.path==='/Properties/PolicyDocument/Statement'||d.path.startsWith('/Properties/Targets/0/Input/')))justification=[...p3021,...p4008].join('; ');
      else if(id==='ProcessingDeadLetterPolicy1EE9E753'&&d.path.includes('/aws:SourceArn/'))justification='Exact allow/deny C1 deterministic default-bus source ARN';
      else{assert.ok(imports(r).length>0,'unclassified raw delta '+id+d.path);justification='Versioned import/reference representation; complete expanded resource equals the independently transformed frozen baseline, with no security-property normalization';}
      return {...d,approved_justification:justification};}),accepted_MS05_template_comparison:'Exact full-template hash checked separately'});
  }
  return {baseline_monolith_sha256:digest(baseline),counts,total:75,mapping,union};
}
export function contracts(templates:Doc,manifest:Doc):Doc {
  const ex=catalog(templates),rows=csv(join(root,'docs/architecture/adr/0001-seven-stack-exports-v1.csv'));assert.equal(rows.length,32);
  assert.deepEqual(Object.keys(ex).sort(),rows.map(r=>r[0]).sort());const values:Doc[]=[];
  for(const [name,producer,key,contract,consumers] of rows){const [id,...attr]=contract!.split('.');const expected=contract==='literal marathon_photo_dev'?'marathon_photo_dev':attr.join('.')==='Ref'?{Ref:id}:{'Fn::GetAtt':[id,attr.join('.')]};
    assert.equal(ex[name!].owner,producer);assert.deepEqual(ex[name!].value,expected);
    const actual=Object.keys(templates).filter(n=>imports(templates[n]).includes(name!)).sort();assert.deepEqual(actual,consumers?consumers.split(';').sort():[]);
    values.push({name,producer,key,value:expected,current_consumers:actual});
  }
  const actual=Object.fromEntries(Object.entries(templates).map(([n,t])=>[n,[...new Set(imports(t).map(i=>{assert.ok(ex[i]);return ex[i].owner;}))].sort()]));assert.deepEqual(actual,graph);acyclic(actual);
  const edges:string[][]=[];
  for(const n of Object.keys(templates)){
    const artifact=manifest.artifacts[prefix+n];assert.equal(artifact.type,'aws:cloudformation:stack');
    const deps=artifact.dependencies.filter((x:string)=>manifest.artifacts[x]?.type==='aws:cloudformation:stack').sort();assert.deepEqual(deps,graph[n]!.map(x=>prefix+x));
    for(const p of graph[n]!)edges.push([p,n]);assert.equal(artifact.properties.requiresBootstrapStackVersion,34);
    assert.match(artifact.properties.cloudFormationExecutionRoleArn,/cdk-hnb659fds-cfn-exec-role-/);
  }
  assert.equal(Object.values(manifest.artifacts).filter((a:any)=>a.type==='aws:cloudformation:stack').length,7);assert.equal(edges.length,11);
  const n=templates.Network.Resources;
  for(const kind of ['Worker','Database'])for(const i of [1,2]){const id=ex[`${prefix}:Network:v1:${kind}Subnet${i}Id`].value.Ref;
    assert.deepEqual(ex[`${prefix}:Network:v1:${kind}Subnet${i}Az`].value,{'Fn::GetAtt':[id,'AvailabilityZone']});assert.deepEqual(n[id].Properties.AvailabilityZone,{'Fn::Select':[i-1,{'Fn::GetAZs':''}]});}
  for(const [owner,t] of Object.entries(templates) as [string,Doc][]) {
    function refs(v:any):void{if(Array.isArray(v)){v.forEach(refs);return;}if(!v||typeof v!=='object')return;
      if(v.Ref)assert.ok(v.Ref.startsWith('AWS::')||t.Resources[v.Ref]||t.Parameters?.[v.Ref],owner+' unresolved Ref');
      if(v['Fn::GetAtt'])assert.ok(t.Resources[v['Fn::GetAtt'][0]],owner+' cross-template logical reference');Object.values(v).forEach(refs);}
    refs(t);assert.ok(!/SecretString|\{\{resolve:|DatabaseSecret/.test(JSON.stringify(t.Outputs??{})));
  }
  return {exports:values,export_count:32,counts_by_producer:{Network:12,Database:8,Storage:4,Messaging:6,Processing:2},consumer_to_producers:actual,provider_consumer_edges:edges.sort(),edge_count:11,acyclic:true,Network_to_Application:false,paired_subnet_AZs:'PASS',local_reference_resolution:'PASS'};
}
export function acyclic(g:Record<string,string[]>):void{
  const visit=(n:string,active:Set<string>):void=>{assert.ok(!active.has(n),'dependency cycle');assert.ok(g[n],'unknown producer');for(const p of g[n]!)visit(p,new Set([...active,n]));};for(const n of Object.keys(g))visit(n,new Set());
}
export function exportTransition(before:Doc,after:Doc,scope={account:'000000000000',region:'us-east-1'}):void {
  assert.deepEqual(scope,{account:'000000000000',region:'us-east-1'},'cross-account/region contract');
  const old=catalog(before),next=catalog(after),current=catalog(loadCached().templates);
  for(const [name,e] of Object.entries(next) as [string,Doc][]){assert.match(name,/^MarathonPhotoDev:(Network|Database|Storage|Messaging|Processing):v[12]:[A-Za-z0-9]+$/);
    const v1=name.replace(':v2:',':v1:');assert.ok(current[v1],'unregistered key');assert.equal(e.owner,current[v1].owner,'incorrect export owner');
    if(old[name])assert.deepEqual(e.value,old[name].value,'incompatible in-place versioned export change');
    else assert.deepEqual(e.value,current[v1].value,'this model permits only compatible additive aliases');}
  for(const name of Object.keys(old))if(!next[name])assert.ok(!Object.values(before).some(t=>imports(t).includes(name)),'premature export removal');
  const g=Object.fromEntries(Object.entries(after).map(([n,t])=>[n,[...new Set(imports(t).map(i=>{assert.ok(next[i],'missing/incorrect export');return next[i].owner;}))]]));acyclic(g);
}
let cache:ReturnType<typeof loadAssembly>|undefined;
export const loadCached=():ReturnType<typeof loadAssembly>=>cache??=loadAssembly();
export function versionScenarios(T:Doc):Doc[]{
  const out:Doc[]=[];const check=(id:string,f:()=>void,accept:boolean,reason?:RegExp)=>{let result=true;try{f();}catch(error){result=false;assert.ok(error instanceof assert.AssertionError,id+' must reject through a contract assertion');assert.ok(reason,id+' missing rejection reason');assert.match(error.message,reason);}
    assert.equal(result,accept,id);out.push({id,expected:accept?'ACCEPT':'REJECT',actual:result?'ACCEPT':'REJECT',rejection_contract:reason?.source??null,verdict:'PASS'});};
  const v2=structuredClone(T);for(const t of Object.values(v2) as Doc[])for(const [id,o] of Object.entries(t.Outputs??{}) as [string,Doc][])if(o.Export)t.Outputs[id+'V2']={...structuredClone(o),Export:{Name:o.Export.Name.replace(':v1:',':v2:')}};
  check('add-compatible-v2-retaining-all-v1',()=>exportTransition(T,v2),true);
  const mixed=structuredClone(v2);mixed.Application=JSON.parse(JSON.stringify(mixed.Application).replaceAll(':v1:',':v2:'));
  check('migrate-one-consumer-with-v1-importers-remaining',()=>exportTransition(v2,mixed),true);
  const release=structuredClone(mixed);for(const t of Object.values(release) as Doc[])for(const [id,o] of Object.entries(t.Outputs??{}) as [string,Doc][])if(o.Export?.Name.includes(':v1:'))delete t.Outputs[id];
  check('reject-v1-removal-with-other-importers',()=>exportTransition(mixed,release),false,/premature export removal/);
  const changed=structuredClone(v2);changed.Database.Outputs.DatabaseName.Value='incompatible';check('reject-in-place-v1-value-change',()=>exportTransition(v2,changed),false,/incompatible in-place versioned export change/);
  const migrated=structuredClone(v2);
  function move(v:any):void{if(!v||typeof v!=='object')return;if(v['Fn::ImportValue'])v['Fn::ImportValue']=v['Fn::ImportValue'].replace(':v1:',':v2:');Object.values(v).forEach(move);}move(migrated);
  check('migrate-all-consumers-before-retirement',()=>exportTransition(v2,migrated),true);assert.equal(Object.values(migrated).flatMap(imports).filter(x=>x.includes(':v1:')).length,0);
  const retired=structuredClone(migrated);for(const t of Object.values(retired) as Doc[])for(const [id,o] of Object.entries(t.Outputs??{}) as [string,Doc][])if(o.Export?.Name.includes(':v1:'))delete t.Outputs[id];
  check('retire-v1-after-prior-state-released-imports',()=>exportTransition(migrated,retired),true);
  for(const account of ['111111111111'])check('reject-cross-account',()=>exportTransition(T,v2,{account,region:'us-east-1'}),false,/cross-account\/region contract/);
  check('reject-cross-region',()=>exportTransition(T,v2,{account:'000000000000',region:'us-west-2'}),false,/cross-account\/region contract/);
  const missing=structuredClone(T);missing.Application.Resources.DemoApiRoleDefaultPolicy5BF8A044.Properties.PolicyDocument.Statement[0].Resource={'Fn::ImportValue':'MarathonPhotoDev:Database:v1:WrongSecretArn'};check('reject-misspelled-import',()=>exportTransition(T,missing),false,/missing\/incorrect export/);
  const cycle=structuredClone(T);cycle.Database.Outputs.Invalid={Value:{'Fn::ImportValue':'MarathonPhotoDev:Processing:v1:WorkerFunctionName'}};check('reject-dependency-cycle',()=>exportTransition(T,cycle),false,/dependency cycle/);
  const owner=structuredClone(T);owner.Storage.Outputs.Invalid=structuredClone(T.Database.Outputs.DatabaseName);check('reject-duplicate-export-ownership',()=>exportTransition(T,owner),false,/duplicate export/);
  const wrong=structuredClone(T);wrong.Database.Outputs.DatabaseName.Export.Name='MarathonPhotoDev:Database:v1:WrongName';check('reject-incorrect-export-name',()=>exportTransition(T,wrong),false,/unregistered key/);
  return out;
}
const stateful=new Set(['AWS::RDS::DBInstance','AWS::SecretsManager::Secret','AWS::SecretsManager::SecretTargetAttachment','AWS::S3::Bucket','AWS::S3::BucketPolicy','AWS::SQS::Queue','AWS::SQS::QueuePolicy']);
export function statefulAcceptance(before:Doc,after:Doc,inventory:Doc={mode:'regression'}):void{
  if(inventory.mode==='snapshot-lifecycle'){
    const db=before.Database.Resources.DatabaseB269D8BB;assert.equal(db.DeletionPolicy,'Snapshot');assert.equal(db.UpdateReplacePolicy,'Snapshot');
    assert.equal(inventory.skip_final_snapshot,false,'snapshot skipping rejected');
    assert.equal(inventory.provider_identifier_contract,'ESTABLISHED_BY_SEPARATE_PINNED_EVIDENCE','unknown provider snapshot contract');
    assert.fail('MS06 cannot authorize snapshot lifecycle or stateful operations');
  }
  if(inventory.mode==='fresh-create'){assert.equal(inventory.absence_proven,true,'inventory unknown');assert.deepEqual(inventory.collisions,[],'physical-name collision');assert.deepEqual(inventory.legacy_owners,[],'legacy ownership conflict');}
  for(const [owner,t] of Object.entries(before) as [string,Doc][])for(const [id,r] of Object.entries(t.Resources) as [string,Doc][])if(stateful.has(r.Type))assert.deepEqual(after[owner]?.Resources?.[id],r,'stateful replacement/deletion/migration requires separate authorization '+id);
  for(const [owner,t] of Object.entries(before) as [string,Doc][])if(Object.keys(catalog(before)).some(n=>catalog(before)[n].owner===owner&&Object.values(before).some(s=>imports(s).includes(n))))
    assert.deepEqual(after[owner].Resources,t.Resources,'producer change while imports retained');
}
export function statefulScenarios(T:Doc):Doc[]{
  const out:Doc[]=[];const check=(id:string,f:()=>void,accept=false,reason=/stateful replacement\/deletion\/migration requires separate authorization/)=>{let actual=true;try{f();}catch(error){actual=false;assert.ok(error instanceof assert.AssertionError,id+' must reject through a contract assertion');assert.match(error.message,reason);}
    assert.equal(actual,accept,id);out.push({id,expected:accept?'ACCEPT':'REJECT',actual:actual?'ACCEPT':'REJECT',rejection_contract:accept?null:reason.source,verdict:'PASS'});};
  check('unchanged-offline-regression',()=>statefulAcceptance(T,structuredClone(T)),true);
  for(const [owner,t] of Object.entries(T) as [string,Doc][])for(const [id,r] of Object.entries(t.Resources) as [string,Doc][])if(stateful.has(r.Type)){
    for(const property of ['DeletionPolicy','UpdateReplacePolicy']){const x=structuredClone(T);x[owner].Resources[id][property]='Delete';check('reject-'+id+'-'+property,()=>statefulAcceptance(T,x));}
    const deleted=structuredClone(T);delete deleted[owner].Resources[id];check('reject-delete-'+id,()=>statefulAcceptance(T,deleted));
  }
  for(const [key,value] of [['DBInstanceIdentifier','replacement'],['DeletionProtection',false],['EngineVersion','18.0'],['DeleteAutomatedBackups',true]]){const x=structuredClone(T);x.Database.Resources.DatabaseB269D8BB.Properties[key as string]=value;check('reject-database-'+key,()=>statefulAcceptance(T,x));}
  check('snapshot-lifecycle-unknown-remains-blocked',()=>statefulAcceptance(T,T,{mode:'snapshot-lifecycle',skip_final_snapshot:false}),false,/unknown provider snapshot contract/);
  check('snapshot-skip-rejected',()=>statefulAcceptance(T,T,{mode:'snapshot-lifecycle',skip_final_snapshot:true}),false,/snapshot skipping rejected/);
  const replaced=structuredClone(T);replaced.Network.Resources.Network1C6012B5.Properties.CidrBlock='10.43.0.0/16';check('reject-producer-replacement-with-importers',()=>statefulAcceptance(T,replaced),false,/producer change while imports retained/);
  for(const owner of Object.keys(T)){check('reject-physical-collision-'+owner,()=>statefulAcceptance(T,T,{mode:'fresh-create',absence_proven:true,collisions:[owner],legacy_owners:[]}),false,/physical-name collision/);check('reject-legacy-owner-'+owner,()=>statefulAcceptance(T,T,{mode:'fresh-create',absence_proven:true,collisions:[],legacy_owners:['MarathonPhotoDev:'+owner]}),false,/legacy ownership conflict/);}
  check('reject-unverified-absence',()=>statefulAcceptance(T,T,{mode:'fresh-create',absence_proven:false,collisions:[],legacy_owners:[]}),false,/inventory unknown/);
  check('synthetic-proven-absence-only-model',()=>statefulAcceptance(T,T,{mode:'fresh-create',absence_proven:true,collisions:[],legacy_owners:[]}),true);
  return out;
}
export function verify(directory?:string):Doc {
  const {templates:T,manifest}=directory?loadAssembly(directory):loadCached();const r=reconcile(T),c=contracts(T,manifest);
  const prior=read(join(root,'docs/exec-plans/p3-002-ms05/verification-evidence.json'));const hashes=Object.fromEntries(Object.entries(T).map(([n,t])=>[prefix+n,digest(t)]));
  // Reinsert exactly the historical rule solely for the frozen complete-template comparison.
  const historicalGuard={"Assertions":[{"Assert":{"Fn::Equals":["MS04_LOCAL_ONLY","DEPLOYMENT_PROHIBITED"]},"AssertDescription":"MS-04 is a local transition. No deployment is permitted; MS-05 and later gates remain outstanding."}]};
  // Reconstruct only the historical concurrency property for the frozen hash comparison.
  // The actual candidate remains independently checked by reconcile().
  const historicalT=structuredClone(T);
  const historicalMapping=historicalT.Processing.Resources.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties;
  assert.equal(historicalMapping.Enabled,false);
  assert.equal(Object.hasOwn(historicalMapping,'ScalingConfig'),false);
  historicalMapping.ScalingConfig={MaximumConcurrency:2};
  // Remove exactly the accepted P3-021 additions for the same frozen comparison.
  withoutP6060(P6060_DATABASE,historicalT.Database.Resources[P6060_DATABASE]);
  withoutP4012(P4012_WORKER_POLICY,historicalT.Processing.Resources[P4012_WORKER_POLICY]);
  for(const id of [P4008_WORKER_POLICY,P4008_SCHEDULE])withoutP4008(id,historicalT.Processing.Resources[id]);
  for(const id of [P3021_WORKER_POLICY,P3021_SCHEDULE])withoutP3021(id,historicalT.Processing.Resources[id]);
  const historicalHashes=Object.fromEntries(Object.entries(historicalT).map(([n,t])=>[prefix+n,digest({...t,Rules:{...t.Rules,MS04TransitionalDeploymentProhibited:historicalGuard}})]));
  assert.deepEqual(historicalHashes,prior.template_canonical_sha256);
  for(const t of Object.values(T) as Doc[]){assert.equal(Object.hasOwn(t.Rules,'MS04TransitionalDeploymentProhibited'),false);assert.deepEqual(t.Rules.DevelopmentDeploymentOnly,read(join(root,'infra/test/fixtures/ms04-baseline.json')).Rules.DevelopmentDeploymentOnly);}
  for(const id of ['Worker11F36D0F','UploadCleanup938E33F2'])assert.equal(T.Processing.Resources[id].Properties.ReservedConcurrentExecutions,0);
  assert.equal(T.Processing.Resources.WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661.Properties.Enabled,false);assert.equal(T.Processing.Resources.UploadCleanupSchedule66CEE25C.Properties.State,'DISABLED');
  const plan=bootstrapPlan();assert.equal(digest(foundationWithoutP3021(foundationWithoutP4008(foundationWithoutP4012(plan.foundation)))),'45401afe75d7a9d341b8b53833336e9a6ebea70734f19a792b0de794787584ae');assert.equal(digest(plan.bootstrap),'ef4b3029ca680ad302f3b44d85994093351bf7a9ab3c9a2a99a9c85a6d8552e6');
  const auth=authorizationMatrix(T,plan.foundation,plan.bootstrap);
  return {resource:r,contracts:c,template_sha256:hashes,authorization:auth.matrix,quotas:auth.quotas,C1:auth.C1,version_scenarios:versionScenarios(T),stateful_scenarios:statefulScenarios(T)};
}
if(require.main===module){const result=verify(process.argv[3]);const directory=process.argv[2]!;const base={baseline_head:'7b4342578883dc46655cf236bbf395d590bf7623',scope:'Executable offline acceptance/regression model; no AWS operations, live simulation or MS07 adapter enforcement. AWS NO-GO.'};
  const {union,...resource}=result.resource;
  for(const [name,body] of Object.entries({'resource-reconciliation':resource,'contract-evidence':{...result.contracts,template_sha256:result.template_sha256,C1:result.C1},'authorization-matrix':result.authorization,'policy-quota-evidence':result.quotas,'export-lifecycle-scenarios':{cases:result.version_scenarios},'stateful-replacement-scenarios':{cases:result.stateful_scenarios}}))
    writeFileSync(join(directory,name+'.json'),JSON.stringify({...base,...body as Doc},null,2)+'\n');
  console.log('PASS MS06 whole union, contracts, authorization layers, quotas and lifecycle models');
}
