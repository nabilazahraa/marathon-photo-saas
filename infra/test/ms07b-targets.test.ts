import test from 'node:test';
import assert from 'node:assert/strict';
import {createHmac,randomBytes} from 'node:crypto';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as m from '../lib/operations/ms07b-index';
export {m,assert,test,fs,path};
export const ACCOUNT='123456789012'; // synthetic offline test account only
export const SID_SUFFIX='00000000-0000-0000-0000-000000000001';
export const CID_SUFFIX='00000000-0000-0000-0000-000000000002';
export const clone=<T>(v:T):T=>JSON.parse(JSON.stringify(v)) as T;
export const H=(v:unknown):string=>createHmac('sha256',Buffer.alloc(32,7)).update(JSON.stringify(v)).digest('hex');
export function fixture(name:m.Stack=m.STACKS[0],operation:m.Mutation='RollbackStack') {
  fs.mkdirSync(path.join(process.cwd(),'.tools'),{recursive:true});
  const root=fs.mkdtempSync(path.join(process.cwd(),'.tools','ms07b-test-'));
  const key=randomBytes(32);let clock=1000;const revoked=new Set<string>();let serial=0;
  const purposes=['plan',...m.GATE_NAMES.map(x=>'gate:'+x),'custody','dispatch-claim','creation','provider-idempotency','transport',
    ...m.READS.map(x=>'read:'+x),...['absence','before','review','terminal'].map(x=>'readback:'+x)];
  const trust=new m.EvidenceVerifier(purposes.map(purpose=>({issuer:'synthetic-offline-authority',purpose,key})),()=>clock,id=>revoked.has(id));
  function sign(purpose:string,context:string,body:unknown):m.Obj {
    const unsigned={version:1,issuer:'synthetic-offline-authority',purpose,context,issuedAt:900,expiresAt:2000,id:'synthetic-'+(++serial),body};
    return clone({...unsigned,signature:createHmac('sha256',key).update(m.canonical(unsigned)).digest('hex')}) as m.Obj;
  }
  const fresh=operation==='CreateChangeSet'||operation==='ExecuteChangeSet';
  const target:m.Target={name,account:ACCOUNT,region:'us-east-1',partition:'aws',role:`arn:aws:iam::${ACCOUNT}:role/cdk-hnb659fds-cfn-exec-role-${ACCOUNT}-us-east-1`,generation:1,stackId:null};
  const stackId=`arn:aws:cloudformation:us-east-1:${ACCOUNT}:stack/${name}/${SID_SUFFIX}`;
  const changeSetId=`arn:aws:cloudformation:us-east-1:${ACCOUNT}:changeSet/synthetic-reviewed/${CID_SUFFIX}`;
  if(!fresh)target.stackId=stackId;
  const tagPairs=[{Key:'env',Value:'dev'},{Key:'project',Value:'marathon-photo'},{Key:'task',Value:'P3-002'}];
  const paramPairs=[{ParameterKey:'ApprovedDevAccount',ParameterValue:ACCOUNT},{ParameterKey:'BootstrapVersion',ParameterValue:'/cdk-bootstrap/hnb659fds/version'}];
  if(name==='MarathonPhotoDevMonitoring')paramPairs.push({ParameterKey:'ApprovedAlertEmail',ParameterValue:'review@example.invalid'},{ParameterKey:'AlertDestinationApproval',ParameterValue:'synthetic-offline-only'});
  const counts:Record<m.Stack,number>={MarathonPhotoDevNetwork:35,MarathonPhotoDevDatabase:9,MarathonPhotoDevStorage:4,MarathonPhotoDevMessaging:4,MarathonPhotoDevApplication:4,MarathonPhotoDevProcessing:8,MarathonPhotoDevMonitoring:11};
  const resources:Record<string,unknown>={};
  for(let i=0;i<counts[name];i++)resources['SyntheticResource'+i]={Type:'AWS::SNS::Topic',Properties:{DisplayName:'synthetic-offline-'+i},DeletionPolicy:'Retain',UpdateReplacePolicy:'Retain'};
  const content={template:JSON.stringify({Resources:resources}),assets:[{reference:'synthetic-asset',version:'immutable-v1',bytes:'synthetic bytes'}],parameters:paramPairs,tags:tagPairs,templateURL:'https://template.example.invalid/synthetic-v1'};
  let boundStack:string|null=fresh?null:stackId;let boundChange:string|null=null;
  const optionalTags:{Key:string;Value:string}[]=[];
  const scope=():m.Scope=>({target,stackId:boundStack,changeSetId:boundChange,optionalTags,parameters:paramPairs,tags:tagPairs,templateURL:content.templateURL});
  const requests:Record<m.Mutation,m.Obj>={
    CreateChangeSet:{StackName:name,RoleARN:target.role,ChangeSetName:'synthetic-reviewed',ChangeSetType:'CREATE',ClientToken:'synthetic-create-token',Tags:tagPairs,IncludeNestedStacks:false,ImportExistingResources:false,OnStackFailure:'DO_NOTHING',TemplateURL:content.templateURL,Parameters:paramPairs,
      ...(['MarathonPhotoDevApplication','MarathonPhotoDevProcessing'].includes(name)?{Capabilities:['CAPABILITY_NAMED_IAM']}:{})},
    ExecuteChangeSet:{StackName:stackId,ChangeSetName:changeSetId,ClientRequestToken:'synthetic-execute-token',RetainExceptOnCreate:false},
    RollbackStack:{StackName:stackId,RoleARN:target.role,ClientRequestToken:'synthetic-rollback-token',RetainExceptOnCreate:false},
    ContinueUpdateRollback:{StackName:stackId,RoleARN:target.role,ClientRequestToken:'synthetic-continue-token'},
  };
  const census=Object.entries(resources).map(([logicalId,r])=>({logicalId,type:'AWS::SNS::Topic',physicalIdentityDigest:m.bytesDigest('synthetic-resource-'+logicalId),ownerStackId:stackId,configurationDigest:H(r),deletionPolicy:'Retain',updateReplacePolicy:'Retain'}));
  const observation=(status:string,review=false):m.Obj=>({target:{...target,stackId:fresh?stackId:target.stackId},stackId,status,role:review?null:target.role,census,
    retained:[{identityDigest:H('retained'),custodianDigest:H('custodian'),retentionDigest:H('retention')}],snapshots:[{identityDigest:H('snapshot'),authorizationDigest:H('authorization'),custodianDigest:H('custodian')}],
    policies:[{identityDigest:H('identity'),effectivePolicyDigest:H('policy'),trustDigest:H('trust'),boundaryDigest:H('boundary')}],
    protection:{termination:true,databaseDeletion:true},imports:[],exports:[],drift:'IN_SYNC',producers:[H('producer1'),H('producer2')],
    runtime:{functions:[{identityDigest:H('worker'),reservedConcurrency:0},{identityDigest:H('cleanup'),reservedConcurrency:0}],eventSourceMapping:false,cleanupSchedule:'DISABLED'},
    tags:tagPairs,template:H('template'),baseline:H('baseline'),remediation:H('remediation'),bootstrapVersion:34,generation:1});
  const late=['MarathonPhotoDevProcessing','MarathonPhotoDevMonitoring'].includes(name);
  const expected:m.Obj={absence:{target:{...target},result:'AUTHORIZED_ABSENT',collisionDigest:H('collisions'),inventoryDigest:H('complete-census'),bootstrapVersion:34,generation:1},
    before:observation(operation==='ContinueUpdateRollback'?'UPDATE_ROLLBACK_FAILED':'UPDATE_FAILED'),review:{target:{...target,stackId},stackId,status:'REVIEW_IN_PROGRESS',role:null,creationRequestDigest:m.digest(requests.CreateChangeSet),protection:{termination:false},bootstrapVersion:34,generation:1},terminal:observation(fresh?'CREATE_COMPLETE':'UPDATE_ROLLBACK_COMPLETE'),
    changes:{identity:{stack:stackId,id:changeSetId,status:'CREATE_COMPLETE',execution:'AVAILABLE',created:'2026-12-02T00:00:00Z',content:H('reviewed-change-content')},
      changes:Object.entries(resources).map(([logicalId,r])=>({logicalId,type:'AWS::SNS::Topic',action:'Add',replacement:'False',propertiesDigest:H(r),nested:false,imported:false}))}};
  if(!fresh)(expected.before as m.Obj).target={...target};
  for(const stage of ['before','terminal']) {
    const body=expected[stage] as m.Obj;const rt=body.runtime as m.Obj;rt.phase=late?'PROCESSING_PRESENT':'BEFORE_PROCESSING';
    if(!late){rt.functions=[];rt.eventSourceMapping=null;rt.cleanupSchedule=null;}
    const protection=body.protection as m.Obj;protection.termination=false;protection.databaseDeletion=name==='MarathonPhotoDevNetwork'?null:true;
  }
  const observed=clone(expected);const readEnvelopes:Record<string,unknown>={};
  function sealReads(){for(const stage of ['absence','before','review','terminal']) {
    const body=observed[stage] as m.Obj;readEnvelopes[stage]=sign('readback:'+stage,m.digest(body.target),body);
  }}sealReads();
  let generation=1;let exclusive=true;let claims=0;const consumed=new Set<string>();let owner:{id:string;requestDigest:string;claimDigest:string}|null=null;
  const authority:m.CustodyAuthority={
    current:t=>sign('custody',m.digest(t),{generation,exclusive}),
    compareAndClaim:(input)=>{assert.equal(input.target.generation,generation);
      if(owner && owner.id!==input.operationId){const prior=journal.operation(owner.id).at(-1);const continuation=prior?.state==='ACCEPTED' && prior.evidence.operation==='CreateChangeSet' && input.operation==='ExecuteChangeSet';m.check(prior?.state==='VERIFIED'||continuation,'SYNTHETIC_CAS_BUSY');}
      if(owner && owner.id===input.operationId)m.check(owner.requestDigest===input.requestDigest && consumed.has(owner.claimDigest),'SYNTHETIC_CAS_BUSY');
      const claim=sign('dispatch-claim',m.digest(input),{generation,claimed:true});owner={id:input.operationId,requestDigest:input.requestDigest,claimDigest:m.digest(claim)};return claim;},
    consume:(claim,input)=>{const id=m.digest(claim);if(generation!==input.target.generation || !exclusive || consumed.has(id) || owner?.id!==input.operationId || owner.claimDigest!==id)return false;consumed.add(id);claims++;return true;},
  };
  const custody=new m.Custody(authority,trust);let anchor:m.Anchor={sequence:0,digest:'0'.repeat(64)};
  const anchorPort:m.JournalAnchor={read:()=>clone(anchor),compareAndAppend:(prior,next)=>{if(JSON.stringify(prior)!==JSON.stringify(anchor))return false;anchor=clone(next);return true;}};
  let faultWindow:string|null=null;let hook:(w:string)=>void=()=>{};
  const fault:m.Fault=w=>{hook(w);if(w===faultWindow)throw new m.Stop('INJECTED_'+w);};
  const journal=new m.PrivateJournal(root,'synthetic-journal',key,anchorPort,fault);
  const client={runtime:'Node24.14.1',typescript:'5.9.3',types:'22.20.5',yaml:'2.9.1',reviewedClientDigest:H('pinned-client-contract')};
  let activeOperation=operation;let planEnvelope:unknown;
  let requestOverride:m.Obj|null=null;
  function sealPlan(op:m.Mutation=activeOperation){activeOperation=op;const request=requestOverride??requests[op];
    const p={id:'synthetic-'+op,target:clone(target),releaseHead:'4bf2b5cf87338fe5fb4e6cd3975520457d07e327',templatePolicyDigest:H('approved-policy'),content:m.contentIdentity(content),requests:{[op]:request},expected:clone(expected),optionalTags,client,gates:{}};
    const binding={operation:op,target:p.target,releaseHead:p.releaseHead,templatePolicyDigest:p.templatePolicyDigest,requestDigest:m.digest(request),contentDigest:m.digest(p.content),planId:p.id,normativePlanDigest:m.digest(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='gates')))};
    for(const gate of m.GATE_NAMES)(p.gates as Record<string,unknown>)[gate]=sign('gate:'+gate,m.digest(binding),{decision:gate==='F2Lifecycle'?'EXACT_OPERATION_AUTHORIZED_F2_REMAINS_OPEN':gate==='sharedRoleDisposition'?'EXACT_OPERATION_RISK_ACCEPTED':'EXACT_OPERATION_AUTHORIZED'});
    planEnvelope=sign('plan','MS07B',p);
  }sealPlan();
  const gates=new m.AuthenticatedGates(trust,()=>planEnvelope,ACCOUNT,client,'4bf2b5cf87338fe5fb4e6cd3975520457d07e327');
  let outcome:m.Outcome='ACCEPTED';let transform:(call:m.Recorded,body:m.Obj)=>m.Obj=(_,b)=>b;let pageSize=100;
  const callOrder:string[]=[];
  const transport=new m.RecordingTransport(scope,custody,trust,call=>{
    callOrder.push(call.operation);
    if((m.MUTATIONS as readonly string[]).includes(call.operation)) {
      let response:m.Obj={};if(call.operation==='CreateChangeSet')response={StackId:stackId,ChangeSetId:changeSetId,creationEvidence:sign('creation',m.digest({requestDigest:m.digest(call.request),StackId:stackId,ChangeSetId:changeSetId}),{request:call.request,role:target.role,inputDigest:m.digest(m.contentIdentity(content))})};
      const body=transform(call,{outcome,response});return sign('transport',m.digest(call),body);
    }
    let body:m.Obj={};
    if(call.operation==='DescribeStacks')body={Stacks:[{StackId:stackId,StackName:name,StackStatus:fresh?'CREATE_COMPLETE':'UPDATE_ROLLBACK_COMPLETE',RoleARN:target.role}]};
    if(call.operation==='DescribeStackEvents')body={StackEvents:[{StackId:stackId,EventId:'synthetic-event',Timestamp:'2026-12-02T00:00:00Z',ResourceStatus:fresh?'CREATE_COMPLETE':'UPDATE_ROLLBACK_COMPLETE'}]};
    if(call.operation==='DescribeStackResources')body={StackResources:census.map(r=>({StackId:stackId,LogicalResourceId:r.logicalId,ResourceType:r.type,PhysicalResourceId:'synthetic-resource-'+r.logicalId,ResourceStatus:'CREATE_COMPLETE',Timestamp:'2026-12-02T00:00:00Z'}))};
    if(call.operation==='GetTemplate')body={TemplateBody:content.template};
    if(call.operation==='DescribeChangeSet') {
      const cs=expected.changes as m.Obj;const identity=cs.identity as m.Obj;const all=cs.changes as m.Obj[];const start=call.request.NextToken?Number(String(call.request.NextToken).slice(1)):0;
      body={StackId:stackId,ChangeSetId:changeSetId,Status:identity.status!,ExecutionStatus:identity.execution!,ChangeSetType:'CREATE',CreationTime:identity.created!,ContentDigest:identity.content!,Changes:all.slice(start,start+pageSize),NextToken:start+pageSize<all.length?'p'+(start+pageSize):null};
    }
    return sign('read:'+call.operation,m.digest(call),transform(call,body));
  });
  const readbacks=new m.Readbacks({observe:stage=>readEnvelopes[stage]},trust);
  const deps:m.Dependencies={gates,custody,journal,transport,readbacks,trust,content:()=>content,fault};
  const freshSession=new m.FreshCreate(deps,scope);const recovery=new m.Recovery(deps,scope);
  function create(){sealPlan('CreateChangeSet');const result=freshSession.create(requests.CreateChangeSet);boundStack=result.StackId as string;boundChange=result.ChangeSetId as string;return result;}
  function execute(){sealPlan('ExecuteChangeSet');return freshSession.execute(requests.ExecuteChangeSet);}
  function recover(){return recovery.recover(activeOperation==='ContinueUpdateRollback'?'UPDATE_ROLLBACK_FAILED':'UPDATE_FAILED',requests[activeOperation]);}
  return {root,key,trust,sign,target,stackId,changeSetId,content,scope,requests,expected,observed,readEnvelopes,sealReads,sealPlan,client,gates,custody,authority,anchorPort,journal,transport,readbacks,deps,freshSession,recovery,create,execute,recover,callOrder,optionalTags,
    setEnvelope:(x:unknown)=>{planEnvelope=x;},envelope:()=>clone(planEnvelope) as m.Obj,setClock:(n:number)=>{clock=n;},revoked,
    setGeneration:(n:number)=>{generation=n;},setExclusive:(b:boolean)=>{exclusive=b;},claims:()=>claims,
    setFault:(w:string|null)=>{faultWindow=w;},setHook:(h:(w:string)=>void)=>{hook=h;},setOutcome:(o:m.Outcome)=>{outcome=o;},setTransform:(f:typeof transform)=>{transform=f;},setPageSize:(n:number)=>{pageSize=n;},
    setRequestOverride:(r:m.Obj|null)=>{requestOverride=r;},bind:()=>{boundStack=stackId;boundChange=changeSetId;},setBound:(s:string|null,c:string|null)=>{boundStack=s;boundChange=c;},
    mutations:()=>transport.recorded().filter(c=>(m.MUTATIONS as readonly string[]).includes(c.operation)),
  };
}
// Shared synthetic fixtures live in this authorized test path; imports do not register duplicate tests.
if(require.main===module) {
  test('MS07B targets: seven exact names, account/region/partition/role/generation/StackId substitution rejected',()=>{
    for(const name of m.STACKS){const f=fixture(name);assert.equal(m.target(f.target,ACCOUNT,false).name,name);
      for(const patch of [{name:name+'Extra'},{name:'MarathonPhotoDev'},{name:'SecurityFoundation'},{name:'CDKToolkit'},{account:'999999999999'},{region:'us-west-2'},{partition:'aws-cn'},{role:f.target.role+'Extra'},{generation:0},{stackId:f.stackId+'x'}]) assert.throws(()=>m.target({...f.target,...patch},ACCOUNT,false));}
  });
  test('MS07B tags: literal required pairs, duplicate, optional and malformed cases',()=>{
    const good=[{Key:'env',Value:'dev'},{Key:'project',Value:'marathon-photo'},{Key:'task',Value:'P3-002'}];m.tags(good);
    for(let i=0;i<3;i++){assert.throws(()=>m.tags(good.filter((_,j)=>j!==i)));const bad=clone(good);bad[i]!.Value='wrong';assert.throws(()=>m.tags(bad));}
    for(const v of [[...good,good[0]], [...good,{Key:'unapproved',Value:'x'}],null,{},[...good,{Key:'x',Value:3}],good.map(x=>({...x,extra:false}))])assert.throws(()=>m.tags(v));
    const optional={Key:'reviewed-synthetic',Value:'offline'};m.tags([...good,optional],[optional]);assert.throws(()=>m.tags(good,[optional]));
  });
  test('MS07B parameters: every stack schema, required and optional constraints',()=>{
    for(const name of m.STACKS){const f=fixture(name);const good=f.content.parameters;m.parameters(good,f.target);
      for(const v of [good.slice(1),[...good,good[0]],[...good,{ParameterKey:'Unapproved',ParameterValue:'x'}],good.map(x=>({...x,UsePreviousValue:false})),good.map(x=>({...x,ParameterValue:null}))])assert.throws(()=>m.parameters(v,f.target));}
    const s=fixture('MarathonPhotoDevStorage');m.parameters([...s.content.parameters,{ParameterKey:'UploadOrigin',ParameterValue:'https://example.invalid'}],s.target);
    assert.throws(()=>m.parameters([...s.content.parameters,{ParameterKey:'UploadOrigin',ParameterValue:'http://foreign.invalid'}],s.target));
    const p=fixture('MarathonPhotoDevProcessing');for(const k of ['CleanupOrganizationId','CleanupEventId']){m.parameters([...p.content.parameters,{ParameterKey:k,ParameterValue:'00000000-0000-0000-0000-000000000000'}],p.target);assert.throws(()=>m.parameters([...p.content.parameters,{ParameterKey:k,ParameterValue:'invalid'}],p.target));}
  });
  test('MS07B closed named reads: exact positive fields and each wrong/unknown field/type',()=>{
    const f=fixture();f.bind();const s=f.scope();const reads:{op:m.Read;r:m.Obj}[]=[
      {op:'DescribeStacks',r:{StackName:f.stackId}}, {op:'DescribeStackEvents',r:{StackName:f.stackId,NextToken:'page1'}},
      {op:'DescribeStackResources',r:{StackName:f.stackId}}, {op:'GetTemplate',r:{StackName:f.stackId,TemplateStage:'Original'}},
      {op:'DescribeChangeSet',r:{StackName:f.stackId,ChangeSetName:f.changeSetId,IncludePropertyValues:true,NextToken:'page1'}}];
    for(const {op,r} of reads){m.readShape(op,r,s);assert.throws(()=>m.readShape(op,{...r,RoleARN:f.target.role},s));for(const key of Object.keys(r)){assert.throws(()=>m.readShape(op,{...r,[key]:null},s));}assert.throws(()=>m.readShape(op,{...r,StackName:'CDKToolkit'},s));}
    assert.throws(()=>m.readShape('GetTemplateSummary' as m.Read,{TemplateBody:'x'},s));
  });
}

if(require.main===module)test('MS07B independent regressions S06/S07 prototype parameter and malformed UUID are refused',()=>{
  const f=fixture();for(const key of ['__proto__','constructor','prototype'])assert.throws(()=>m.parameters([...f.content.parameters,{ParameterKey:key,ParameterValue:'unapproved-synthetic'}],f.target),/PARAMETER_SCHEMA/);
  assert.throws(()=>m.changeSetId(f.changeSetId.replace(/[^/]+$/,'-'.repeat(36)),f.target),/CHANGESET_ID/);
});

if(require.main===module)test('MS07B private malformed template bytes never appear in parse errors',()=>{
  const f=fixture();const marker='PRIVATE_SYNTHETIC_PARSE_MARKER';f.content.template=marker;
  assert.throws(()=>m.contentIdentity(f.content),(e:unknown)=>e instanceof m.Stop&&e.reason==='TEMPLATE_JSON'&&!e.message.includes(marker));
});

if(require.main===module)test('MS07B exact string/ARN boundaries reject trailing control characters and foreign identity components',()=>{
  const f=fixture();for(const id of [f.stackId+'\n',f.stackId+'\r\n',f.stackId.replace('us-east-1','us-west-2'),f.stackId.replace('123456789012','999999999999'),f.stackId.replace('arn:aws:','arn:aws-cn:'),f.stackId.replace(f.target.name,'CDKToolkit')])assert.throws(()=>m.stackId(id,f.target));
  assert.throws(()=>m.changeSetId(f.changeSetId+'\n',f.target));assert.throws(()=>m.token('synthetic-token\n'));
  for(const name of ['MarathonPhotoSecurityFoundation','SecurityFoundation','CDKToolkit','MarathonPhotoDev','UnrelatedStack'])assert.throws(()=>m.target({...f.target,name},'123456789012',false));
});
