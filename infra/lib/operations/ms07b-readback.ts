import { check, keys, integer, text, same, digest, Obj, frozen, Fault, noFault, bytesDigest, parseJson } from './ms07b-contract';
import { Target, stackId, tags } from './ms07b-target';
import {RecordingTransport,Scope} from './ms07b-transport';
import {inspectEvents} from './ms07b-pagination';
import {contentIdentity} from './ms07b-provenance';
import { EvidenceVerifier } from './ms07b-provenance';
export type Stage='absence'|'before'|'review'|'terminal';
export interface ReadbackAuthority { observe(stage:Stage,target:Target):unknown }
export class Readbacks {
  constructor(private readonly authority:ReadbackAuthority,private readonly trust:EvidenceVerifier) {}
  verify(stage:Stage,target:Target,expected:unknown,optionalTags:unknown[]):Obj {
    const b=this.trust.verify(this.authority.observe(stage,target),'readback:'+stage,digest(target));
    if(stage==='absence') {
      keys(b,['target','result','collisionDigest','inventoryDigest','bootstrapVersion','generation']);
      same(b.target,target,'READBACK_TARGET');check(b.result==='AUTHORIZED_ABSENT','ABSENCE_NOT_PROVED');
      text(b.collisionDigest,/^[a-f0-9]{64}$/);text(b.inventoryDigest,/^[a-f0-9]{64}$/);
    } else if(stage==='review') {
      keys(b,['target','stackId','status','role','creationRequestDigest','protection','bootstrapVersion','generation']);
      same(b.target,target,'READBACK_TARGET');check(b.stackId===target.stackId,'READBACK_STACK_ID');stackId(b.stackId,target);
      check(b.status==='REVIEW_IN_PROGRESS','REVIEW_STATUS');check(b.role===null||b.role===target.role,'READBACK_ROLE');
      text(b.creationRequestDigest,/^[a-f0-9]{64}$/);const protection=keys(b.protection,['termination']);check(typeof protection.termination==='boolean','PROTECTION');
    } else {
      keys(b,['target','stackId','status','role','census','retained','snapshots','policies','protection','imports','exports',
        'drift','producers','runtime','tags','template','baseline','remediation','bootstrapVersion','generation']);
      same(b.target,target,'READBACK_TARGET');stackId(b.stackId,target);if(target.stackId)check(b.stackId===target.stackId,'READBACK_STACK_ID');
      check(b.role===target.role,'READBACK_ROLE');
      check(Array.isArray(b.census) && b.census.length>0,'RESOURCE_CENSUS');const seen=new Set<string>();
      for(const item of b.census) {const r=keys(item,['logicalId','type','physicalIdentityDigest','ownerStackId','configurationDigest','deletionPolicy','updateReplacePolicy']);
        const id=text(r.logicalId);check(!seen.has(id),'RESOURCE_DUPLICATE');seen.add(id);text(r.type);text(r.physicalIdentityDigest,/^[a-f0-9]{64}$/);text(r.configurationDigest,/^[a-f0-9]{64}$/);
        check(r.ownerStackId===b.stackId,'RESOURCE_OWNER');check(['Retain','Snapshot','Delete'].includes(r.deletionPolicy as string) && ['Retain','Snapshot','Delete'].includes(r.updateReplacePolicy as string),'RESOURCE_RETENTION');}
      for(const k of ['retained','snapshots','policies','imports','exports','producers'])check(Array.isArray(b[k]),'READBACK_CENSUS_ARRAY');
      for(const item of b.policies as unknown[]) {const p=keys(item,['identityDigest','effectivePolicyDigest','trustDigest','boundaryDigest']);for(const v of Object.values(p))text(v,/^[a-f0-9]{64}$/);}
      for(const item of b.retained as unknown[]) {const r=keys(item,['identityDigest','custodianDigest','retentionDigest']);for(const v of Object.values(r))text(v,/^[a-f0-9]{64}$/);}
      for(const item of b.snapshots as unknown[]) {const r=keys(item,['identityDigest','authorizationDigest','custodianDigest']);for(const v of Object.values(r))text(v,/^[a-f0-9]{64}$/);}
      const protection=keys(b.protection,['termination','databaseDeletion']);check(typeof protection.termination==='boolean' && (protection.databaseDeletion===true||protection.databaseDeletion===null),'PROTECTION');
      check(b.drift==='IN_SYNC','DRIFT');tags(b.tags,optionalTags);
      const runtime=keys(b.runtime,['phase','functions','eventSourceMapping','cleanupSchedule']);
      check(runtime.phase==='BEFORE_PROCESSING'||runtime.phase==='PROCESSING_PRESENT','RUNTIME_PHASE');
      if(['MarathonPhotoDevProcessing','MarathonPhotoDevMonitoring'].includes(target.name))check(runtime.phase==='PROCESSING_PRESENT','RUNTIME_PHASE');
      check(Array.isArray(runtime.functions) && runtime.functions.length===(runtime.phase==='PROCESSING_PRESENT'?2:0),'FUNCTION_CENSUS');
      const fids=new Set<string>();for(const f of runtime.functions){const x=keys(f,['identityDigest','reservedConcurrency']);text(x.identityDigest,/^[a-f0-9]{64}$/);check(x.reservedConcurrency===0 && !fids.has(x.identityDigest as string),'FUNCTION_DISABLED');fids.add(x.identityDigest as string);}
      check(runtime.phase==='PROCESSING_PRESENT'?(runtime.eventSourceMapping===false && runtime.cleanupSchedule==='DISABLED'):(runtime.eventSourceMapping===null && runtime.cleanupSchedule===null),'RUNTIME_DISABLED');
      for(const k of ['template','baseline','remediation'])text(b[k],/^[a-f0-9]{64}$/);
      if(stage==='terminal')check(b.status==='CREATE_COMPLETE' || b.status==='UPDATE_ROLLBACK_COMPLETE','TERMINAL_STATUS');
      else check(b.status==='UPDATE_FAILED' || b.status==='UPDATE_ROLLBACK_FAILED','RECOVERY_STATUS');
    }
    integer(b.bootstrapVersion,34);check(b.generation===target.generation,'READBACK_GENERATION');
    same(b,expected,'READBACK_BASELINE');return frozen(b);
  }
}

export function namedTerminalEvidence(transport:RecordingTransport,scope:Scope,status:'CREATE_COMPLETE'|'UPDATE_ROLLBACK_COMPLETE',content:unknown,expected:unknown,fault:Fault=noFault,maxPolls=4):void {
  check(Number.isSafeInteger(maxPolls)&&maxPolls>0&&maxPolls<=20,'POLL_BOUND');let terminal=false;
  for(let i=0;i<maxPolls;i++) {
    fault('DURING_POLL');const p=keys(transport.describeStacks({StackName:scope.stackId}),['Stacks']);check(Array.isArray(p.Stacks)&&p.Stacks.length===1,'STACK_READ');
    const s=keys(p.Stacks[0],['StackId','StackName','StackStatus','RoleARN']);check(s.StackId===scope.stackId&&s.StackName===scope.target.name&&s.RoleARN===scope.target.role,'STACK_READ_IDENTITY');
    if(s.StackStatus===status){terminal=true;break;}
    check(s.StackStatus===(status==='CREATE_COMPLETE'?'CREATE_IN_PROGRESS':'UPDATE_ROLLBACK_IN_PROGRESS'),'POLL_STATUS');
  }
  check(terminal,'POLL_EXHAUSTION');inspectEvents(transport,scope,32,fault);
  const resources=keys(transport.describeStackResources({StackName:scope.stackId}),['StackResources']);check(Array.isArray(resources.StackResources),'RESOURCE_READ');
  const expectedCensus=keys(expected,[],Object.keys(expected as object)).census;check(Array.isArray(expectedCensus),'RESOURCE_READ_EXPECTED');
  const actual=resources.StackResources.map(value=>{const r=keys(value,['StackId','LogicalResourceId','ResourceType','PhysicalResourceId','ResourceStatus','Timestamp']);
    check(r.StackId===scope.stackId,'RESOURCE_READ_OWNER');text(r.ResourceStatus);text(r.Timestamp);return {logicalId:text(r.LogicalResourceId),type:text(r.ResourceType),physicalIdentityDigest:bytesDigest(text(r.PhysicalResourceId)),ownerStackId:r.StackId};});
  check(new Set(actual.map(r=>r.logicalId)).size===actual.length,'RESOURCE_READ_DUPLICATE');
  const approved=expectedCensus.map(r=>{const v=r as Obj;return {logicalId:v.logicalId,type:v.type,physicalIdentityDigest:v.physicalIdentityDigest,ownerStackId:v.ownerStackId};});
  same(actual.sort((a,b)=>a.logicalId.localeCompare(b.logicalId)),approved.sort((a,b)=>String(a.logicalId).localeCompare(String(b.logicalId))),'RESOURCE_READ_CENSUS');
  const template=keys(transport.getTemplate({StackName:scope.stackId,TemplateStage:'Original'}),['TemplateBody'],['StagesAvailable']);
  if(template.StagesAvailable!==undefined){check(Array.isArray(template.StagesAvailable)&&template.StagesAvailable.every(x=>x==='Original'||x==='Processed'),'TEMPLATE_STAGES');}
  const returned=typeof template.TemplateBody==='string'?parseJson(template.TemplateBody,'TEMPLATE_READ_JSON'):template.TemplateBody;
  check(digest(returned)===contentIdentity(content).canonical,'TEMPLATE_READ_CONTENT');
}
