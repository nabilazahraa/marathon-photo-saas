import { check, keys, text, digest, same, frozen, Obj, Fault, noFault } from './ms07b-contract';
import { RecordingTransport, Scope } from './ms07b-transport';
export function inspectChangeSet(transport:RecordingTransport,scope:Scope,approved:unknown,maxPages=32,fault:Fault=noFault):Obj[] {
  check(Number.isSafeInteger(maxPages) && maxPages>=1 && maxPages<=100,'PAGE_BOUND');
  let next:string|undefined;const seenTokens=new Set<string>();const ids=new Set<string>();const changes:Obj[]=[];let coherence:unknown;
  for(let i=0;i<maxPages;i++) {
    fault('EACH_PAGE');
    const page=transport.describeChangeSet({StackName:scope.stackId,ChangeSetName:scope.changeSetId,IncludePropertyValues:true,...(next?{NextToken:next}:{})});
    const p=keys(page,['StackId','ChangeSetId','Status','ExecutionStatus','ChangeSetType','CreationTime','ContentDigest','Changes','NextToken']);
    check(p.StackId===scope.stackId && p.ChangeSetId===scope.changeSetId && p.Status==='CREATE_COMPLETE' && p.ExecutionStatus==='AVAILABLE' && p.ChangeSetType==='CREATE','CHANGESET_STATE');
    text(p.CreationTime,/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z$/);text(p.ContentDigest,/^[a-f0-9]{64}$/);
    const current={stack:p.StackId,id:p.ChangeSetId,status:p.Status,execution:p.ExecutionStatus,created:p.CreationTime,content:p.ContentDigest};
    if(i===0)coherence=current;else same(current,coherence,'PAGE_COHERENCE');
    check(Array.isArray(p.Changes),'PAGE_CHANGES');
    for(const entry of p.Changes) {const ch=keys(entry,['logicalId','type','action','replacement','propertiesDigest','nested','imported']);
      const id=text(ch.logicalId);check(!ids.has(id),'PAGE_DUPLICATE_RESOURCE');ids.add(id);text(ch.type);text(ch.propertiesDigest,/^[a-f0-9]{64}$/);
      check(ch.action==='Add' && ch.replacement==='False' && ch.nested===false && ch.imported===false && ch.type!=='AWS::CloudFormation::Stack','UNREVIEWED_CHANGE');changes.push(frozen(ch));}
    if(p.NextToken===null) {check(changes.length>0,'NO_CHANGE_STOP');same({identity:coherence,changes},approved,'CHANGESET_CONTENT');return frozen(changes);}
    next=text(p.NextToken,/^[A-Za-z0-9+/=_-]{1,1024}$/);check(!seenTokens.has(next),'PAGE_CYCLE');seenTokens.add(next);fault('BETWEEN_PAGES');
  }
  throw new Error('PAGE_EXHAUSTION');
}

export function inspectEvents(transport:RecordingTransport,scope:Scope,maxPages=32,fault:Fault=noFault):Obj[] {
  check(Number.isSafeInteger(maxPages)&&maxPages>0&&maxPages<=100,'EVENT_PAGE_BOUND');
  const tokens=new Set<string>(),ids=new Set<string>();const events:Obj[]=[];let next:string|undefined;let previousTime=Infinity;
  for(let i=0;i<maxPages;i++) {
    fault('EACH_EVENT_PAGE');const p=keys(transport.describeStackEvents({StackName:scope.stackId,...(next?{NextToken:next}:{})}),['StackEvents'],['NextToken']);
    check(Array.isArray(p.StackEvents),'EVENT_PAGE');
    for(const value of p.StackEvents){const e=keys(value,['StackId','EventId','Timestamp','ResourceStatus'],['LogicalResourceId','PhysicalResourceId','ResourceType','ResourceStatusReason','ResourceProperties','ClientRequestToken']);
      check(e.StackId===scope.stackId,'EVENT_STACK');const id=text(e.EventId);check(!ids.has(id),'EVENT_DUPLICATE');ids.add(id);text(e.ResourceStatus);
      text(e.Timestamp,/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z$/);const time=Date.parse(e.Timestamp as string);check(Number.isFinite(time)&&time<=previousTime,'EVENT_COHERENCE');previousTime=time;events.push(frozen(e));}
    if(!Object.hasOwn(p,'NextToken')||p.NextToken===null)return frozen(events);
    next=text(p.NextToken,/^[A-Za-z0-9+/=_-]{1,1024}$/);check(!tokens.has(next),'EVENT_PAGE_CYCLE');tokens.add(next);fault('BETWEEN_EVENT_PAGES');
  }
  throw new Error('EVENT_PAGE_EXHAUSTION');
}
