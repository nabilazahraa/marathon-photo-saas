import { check, keys, digest, frozen, same, Obj, Mutation, Fault, noFault, Stop } from './ms07b-contract';
import { EvidenceVerifier, contentIdentity } from './ms07b-provenance';
import { GateVerifier, Plan } from './ms07b-gates';
import { Target, stackId, changeSetId } from './ms07b-target';
import { Custody, ClaimInput } from './ms07b-custody';
import { PrivateJournal, RecordInput, JournalRecord } from './ms07b-journal';
import { RecordingTransport, Scope, Permit, mutationShape } from './ms07b-transport';
import { Readbacks, Stage, namedTerminalEvidence } from './ms07b-readback';
import { inspectChangeSet } from './ms07b-pagination';
export interface Dependencies { gates:GateVerifier;custody:Custody;journal:PrivateJournal;transport:RecordingTransport;readbacks:Readbacks;trust:EvidenceVerifier;content:()=>unknown;fault?:Fault }
export class OperationSession {
  protected readonly fault:Fault;protected frozenState=false;
  constructor(protected readonly deps:Dependencies,protected readonly scope:()=>Scope) {this.fault=deps.fault??noFault;}

  protected parentFor(request:Obj):JournalRecord {
    const candidates=this.deps.journal.read().filter(r=>r.state==='ACCEPTED' && r.evidence.operation==='CreateChangeSet');
    const matches=candidates.filter(r=>{const result=r.evidence.result as Obj|undefined;const response=result?.response as Obj|undefined;return response?.StackId===request.StackName && response?.ChangeSetId===request.ChangeSetName;});
    check(matches.length===1,'CREATION_PARENT');const parent=matches[0]!;
    const latest=this.deps.journal.operation(parent.operationId).at(-1)!;check(['ACCEPTED','VERIFIED'].includes(latest.state),'CREATION_PARENT');
    check(parent.targetDigest===digest(this.scope().target) && parent.generation===this.scope().target.generation && parent.inputDigest===digest(contentIdentity(this.deps.content())) && parent.requestDigest===digest(parent.evidence.request),'CREATION_PARENT_IDENTITY');
    const response=((parent.evidence.result as Obj).response as Obj);
    const proof=this.deps.trust.verify(response.creationEvidence,'creation',digest({requestDigest:parent.requestDigest,StackId:response.StackId,ChangeSetId:response.ChangeSetId}));
    same(proof,{request:parent.evidence.request,role:this.scope().target.role,inputDigest:parent.inputDigest},'CREATION_PROVENANCE');return parent;
  }

  protected noUnresolvedOperations(...allowed:(string|undefined)[]):void {
    const latest=new Map<string,JournalRecord>();for(const r of this.deps.journal.read())latest.set(r.operationId,r);
    check([...latest.values()].every(r=>r.state==='VERIFIED'||allowed.includes(r.operationId)),'JOURNAL_REQUIRES_RECONCILIATION');
  }
  protected plan(op:Mutation,request:Obj):Plan {check(!this.frozenState,'SESSION_FROZEN');const p=this.deps.gates.verify(op,request,this.deps.content());same(p.target,this.scope().target,'PLAN_TARGET');mutationShape(op,request,this.scope());return p;}
  protected observed(stage:Stage,p:Plan,target:Target):Obj {
    this.fault('BEFORE_READ');const b=this.deps.readbacks.verify(stage,target,p.expected[stage],p.optionalTags);this.fault('AFTER_READ_BEFORE_SEAL');return b;
  }
  protected freeze(id:string,reason:string):never {
    this.frozenState=true;const last=this.deps.journal.operation(id).at(-1);
    if(last && ['INTENT','ACCEPTED','UNCERTAIN','REDELIVERY','VERIFIED','REJECTED_BEFORE_SEND'].includes(last.state))this.deps.journal.append({...this.identity(last),state:'FROZEN',detailDigest:digest({reason})});
    throw new Stop(reason);
  }
  private identity(r:JournalRecord):RecordInput {
    return {operationId:r.operationId,targetDigest:r.targetDigest,generation:r.generation,requestDigest:r.requestDigest,inputDigest:r.inputDigest,tokenDigest:r.tokenDigest,gateDigest:r.gateDigest,custodyDigest:r.custodyDigest,state:r.state,detailDigest:r.detailDigest,evidence:r.evidence};
  }
  protected dispatch(op:Mutation,request:Obj,p:Plan,before:()=>void,allowedPriorId?:string):Obj {
    const id=p.id;check(this.deps.journal.operation(id).length===0,'OPERATION_ALREADY_RECORDED');
    this.noUnresolvedOperations(allowedPriorId);
    const custody=this.deps.custody.current(p.target);const input=this.deps.content();
    const base:RecordInput={operationId:id,targetDigest:digest(p.target),generation:p.target.generation,requestDigest:digest(request),
      inputDigest:digest(contentIdentity(input)),tokenDigest:digest(request.ClientToken??request.ClientRequestToken),gateDigest:digest(p),custodyDigest:digest(custody),state:'INTENT',detailDigest:digest({operation:op}),evidence:{operation:op,request}};
    const intent=this.deps.journal.append(base);
    this.fault('BEFORE_EXECUTE_OR_RECOVERY_DISPATCH');
    const revalidate=()=>{before();const current=this.plan(op,request);same(digest(current),digest(p),'AUTHORIZATION_CHANGED');};
    const finalCheck=()=>{this.deps.custody.current(p.target);same(this.plan(op,request),p,'AUTHORIZATION_CHANGED');this.noUnresolvedOperations(id,allowedPriorId);};
    revalidate();
    const claimInput:ClaimInput={target:p.target,operationId:id,operation:op,requestDigest:digest(request),intentDigest:digest(intent),authorizationDigest:digest(p)};
    const claim=this.deps.custody.claim(claimInput);this.fault('AFTER_CLAIM_BEFORE_SEND');
    const permit:Permit={claim,input:claimInput,revalidate,finalCheck};
    // An interruption after intent/claim is uncertain even if no response was sealed. Restart never assumes non-delivery.
    let result:Obj;
    try {
      if(op==='CreateChangeSet')result=this.deps.transport.createChangeSet(request,permit);
      else if(op==='ExecuteChangeSet')result=this.deps.transport.executeChangeSet(request,permit);
      else if(op==='RollbackStack')result=this.deps.transport.rollbackStack(request,permit);
      else result=this.deps.transport.continueUpdateRollback(request,permit);
      this.fault('AFTER_SEND_BEFORE_RESPONSE');this.fault('AFTER_RESPONSE_BEFORE_SEAL');
    } catch {this.deps.journal.append({...base,state:'UNCERTAIN',detailDigest:digest({unsealed:true})});this.frozenState=true;throw new Stop('OUTCOME_UNCERTAIN');}
    const outcome=result.outcome;
    check(outcome==='ACCEPTED'||outcome==='REJECTED_BEFORE_SEND'||outcome==='UNCERTAIN','OUTCOME');
    this.deps.journal.append({...base,state:outcome,detailDigest:digest(result),evidence:{operation:op,request,result}});
    if(outcome!=='ACCEPTED'){this.frozenState=true;throw new Stop(outcome);}
    return result.response as Obj;
  }
  protected verified(id:string,detail:unknown):void {
    const last=this.deps.journal.operation(id).at(-1);check(last && last.state==='ACCEPTED','VERIFICATION_ORDER');
    this.deps.journal.append({...this.identity(last),state:'VERIFIED',detailDigest:digest(detail)});
  }
  /** Reconciliation never dispatches. A separate provider-proof method controls identical redelivery. */
  reconcile(operation:Mutation,request:Obj,terminalTarget:Target):'VERIFIED_NO_REDISPATCH' {
    const p=this.plan(operation,request);const parent=operation==='ExecuteChangeSet'?this.parentFor(request):undefined;this.noUnresolvedOperations(p.id,parent?.operationId);this.deps.custody.current(p.target);const records=this.deps.journal.operation(p.id);const last=records.at(-1);
    check(last && !['FROZEN','REJECTED_BEFORE_SEND','REDELIVERY'].includes(last.state),'RECONCILIATION_OWNERSHIP');
    same({targetDigest:last.targetDigest,generation:last.generation,requestDigest:last.requestDigest,inputDigest:last.inputDigest,tokenDigest:last.tokenDigest},
      {targetDigest:digest(p.target),generation:p.target.generation,requestDigest:digest(request),inputDigest:digest(contentIdentity(this.deps.content())),tokenDigest:digest(request.ClientToken??request.ClientRequestToken)},'RECONCILIATION_IDENTITY');
    if(operation==='CreateChangeSet'){const accepted=records.find(r=>r.state==='ACCEPTED'&&r.evidence.operation==='CreateChangeSet');check(accepted,'CREATION_RECONCILIATION_PROVENANCE_REQUIRED');const response=((accepted.evidence.result as Obj).response as Obj);check(response.StackId===terminalTarget.stackId,'CREATION_PROVENANCE');const proof=this.deps.trust.verify(response.creationEvidence,'creation',digest({requestDigest:digest(request),StackId:response.StackId,ChangeSetId:response.ChangeSetId}));same(proof,{request,role:p.target.role,inputDigest:last.inputDigest},'CREATION_PROVENANCE');}
    const expectedStatus=operation==='RollbackStack'||operation==='ContinueUpdateRollback'?'UPDATE_ROLLBACK_COMPLETE':'CREATE_COMPLETE';
    let body:Obj;try{namedTerminalEvidence(this.deps.transport,{...this.scope(),stackId:terminalTarget.stackId},expectedStatus,this.deps.content(),p.expected.terminal,this.fault);body=this.observed('terminal',p,terminalTarget);check(body.status===expectedStatus,'RECONCILIATION_TERMINAL');}catch{return this.freeze(p.id,'RECONCILIATION_POSTCHECK_FAILED');}
    if(last.state!=='VERIFIED') {check(['ACCEPTED','UNCERTAIN'].includes(last.state),'RECONCILIATION_UNPROVED_DELIVERY');this.deps.journal.append({...this.identity(last),state:'VERIFIED',detailDigest:digest(body)});}
    if(parent && this.deps.journal.operation(parent.operationId).at(-1)?.state==='ACCEPTED')this.verified(parent.operationId,body);
    return 'VERIFIED_NO_REDISPATCH';
  }
  redeliver(operation:Mutation,request:Obj,providerEvidence:unknown):Obj {
    const p=this.plan(operation,request);const last=this.deps.journal.operation(p.id).at(-1);check(last && ['UNCERTAIN','REJECTED_BEFORE_SEND','INTENT'].includes(last.state),'REDELIVERY_STATE');
    const parent=operation==='ExecuteChangeSet'?this.parentFor(request):undefined;this.noUnresolvedOperations(p.id,parent?.operationId);
    same([last.targetDigest,last.generation,last.requestDigest,last.inputDigest,last.tokenDigest],
      [digest(p.target),p.target.generation,digest(request),digest(contentIdentity(this.deps.content())),digest(request.ClientToken??request.ClientRequestToken)],'REDELIVERY_IDENTITY');
    const proof=this.deps.trust.verify(providerEvidence,'provider-idempotency',digest({operation,requestDigest:last.requestDigest,tokenDigest:last.tokenDigest,operationId:p.id}));
    same(proof,{sameRequest:true,stableToken:true,deliveryGuarantee:'EXACT_SAME_LOGICAL_OPERATION'},'REDELIVERY_UNPROVED');
    // The proof is not a new logical intent; the old identity is retained.
    const before=()=>{
      const stage=operation==='CreateChangeSet'?'absence':operation==='ExecuteChangeSet'?'review':'before';
      const target=stage==='review'?{...p.target,stackId:this.scope().stackId}:p.target;
      const observed=this.observed(stage,p,target);
      if(operation==='RollbackStack')check(observed.status==='UPDATE_FAILED','STATUS_CHANGED');
      if(operation==='ContinueUpdateRollback')check(observed.status==='UPDATE_ROLLBACK_FAILED','STATUS_CHANGED');
      if(operation==='ExecuteChangeSet'){check(observed.creationRequestDigest===parent?.requestDigest,'CREATION_PROVENANCE');inspectChangeSet(this.deps.transport,this.scope(),p.expected.changes,32,this.fault);}
    };
    try{before();}catch{return this.freeze(p.id,'REDELIVERY_PRECHECK_FAILED');}this.deps.custody.current(p.target);this.deps.journal.append({...this.identity(last),state:'REDELIVERY',detailDigest:digest(providerEvidence)});
    const current=this.deps.journal.operation(p.id).at(-1)!;
    const claimInput:ClaimInput={target:p.target,operationId:p.id,operation,requestDigest:last.requestDigest,intentDigest:digest(current),authorizationDigest:digest(p)};
    const claim=this.deps.custody.claim(claimInput);const revalidate=()=>{before();same(this.plan(operation,request),p,'AUTHORIZATION_CHANGED');this.deps.trust.verify(providerEvidence,'provider-idempotency',digest({operation,requestDigest:last.requestDigest,tokenDigest:last.tokenDigest,operationId:p.id}));};
    const finalCheck=()=>{this.deps.custody.current(p.target);same(this.plan(operation,request),p,'AUTHORIZATION_CHANGED');this.noUnresolvedOperations(p.id,parent?.operationId);};
    const permit={claim,input:claimInput,revalidate,finalCheck};let result:Obj;
    try {
      result=operation==='CreateChangeSet'?this.deps.transport.createChangeSet(request,permit):operation==='ExecuteChangeSet'?this.deps.transport.executeChangeSet(request,permit):operation==='RollbackStack'?this.deps.transport.rollbackStack(request,permit):this.deps.transport.continueUpdateRollback(request,permit);
    } catch {this.deps.journal.append({...this.identity(last),state:'UNCERTAIN',detailDigest:digest({redeliveryUnsealed:true})});throw new Stop('OUTCOME_UNCERTAIN');}
    check(['ACCEPTED','UNCERTAIN','REJECTED_BEFORE_SEND'].includes(result.outcome as string),'OUTCOME');
    this.deps.journal.append({...this.identity(last),state:result.outcome as 'ACCEPTED'|'UNCERTAIN'|'REJECTED_BEFORE_SEND',detailDigest:digest(result),evidence:{operation,request,result}});return result;
  }
}
export class FreshCreate extends OperationSession {
  private creation:Obj|null=null;

  reconcileCreation(request:Obj,returned:unknown):Obj {
    const p=this.plan('CreateChangeSet',request);this.deps.custody.current(p.target);const last=this.deps.journal.operation(p.id).at(-1);
    check(last&&['UNCERTAIN','INTENT'].includes(last.state),'CREATION_RECONCILIATION_STATE');this.noUnresolvedOperations(p.id);
    check(last.targetDigest===digest(p.target)&&last.generation===p.target.generation&&last.requestDigest===digest(request)&&last.inputDigest===digest(contentIdentity(this.deps.content()))&&last.tokenDigest===digest(request.ClientToken),'CREATION_RECONCILIATION_IDENTITY');
    const r=keys(returned,['StackId','ChangeSetId','creationEvidence']);stackId(r.StackId,p.target);changeSetId(r.ChangeSetId,p.target);
    const proof=this.deps.trust.verify(r.creationEvidence,'creation',digest({requestDigest:digest(request),StackId:r.StackId,ChangeSetId:r.ChangeSetId}));
    same(proof,{request,role:p.target.role,inputDigest:last.inputDigest},'CREATION_PROVENANCE');
    this.deps.journal.append({operationId:last.operationId,targetDigest:last.targetDigest,generation:last.generation,requestDigest:last.requestDigest,inputDigest:last.inputDigest,tokenDigest:last.tokenDigest,gateDigest:digest(p),custodyDigest:digest(this.deps.custody.current(p.target)),state:'ACCEPTED',detailDigest:digest(r),evidence:{operation:'CreateChangeSet',request,result:{outcome:'ACCEPTED',response:r}}});
    this.creation=frozen({StackId:r.StackId!,ChangeSetId:r.ChangeSetId!,creationEvidence:r.creationEvidence!,request,operationId:p.id});return this.creation!;
  }

  resumeCreation(operationId:string):Obj {
    const history=this.deps.journal.operation(operationId);const last=history.at(-1);
    check(last && ['ACCEPTED','VERIFIED'].includes(last.state),'CREATION_JOURNAL');
    const accepted=history.find(r=>r.state==='ACCEPTED');check(accepted,'CREATION_JOURNAL');
    const e=keys(accepted.evidence,['operation','request','result']);check(e.operation==='CreateChangeSet','CREATION_JOURNAL');
    const result=keys(e.result,['outcome','response']);check(result.outcome==='ACCEPTED','CREATION_JOURNAL');
    const response=keys(result.response,['StackId','ChangeSetId','creationEvidence']);
    const s=this.scope();stackId(response.StackId,s.target);changeSetId(response.ChangeSetId,s.target);
    check(response.StackId===s.stackId && response.ChangeSetId===s.changeSetId,'NEW_IDS_CHANGED');
    check(digest(e.request)===accepted.requestDigest && accepted.inputDigest===digest(contentIdentity(this.deps.content())) && accepted.generation===s.target.generation && accepted.targetDigest===digest(s.target),'CREATION_JOURNAL_IDENTITY');
    const proof=this.deps.trust.verify(response.creationEvidence,'creation',digest({requestDigest:digest(e.request),StackId:response.StackId,ChangeSetId:response.ChangeSetId}));
    same(proof,{request:e.request,role:s.target.role,inputDigest:accepted.inputDigest},'CREATION_PROVENANCE');
    this.creation=frozen({StackId:response.StackId!,ChangeSetId:response.ChangeSetId!,request:e.request!,creationEvidence:response.creationEvidence!,operationId});return this.creation!;
  }
  create(request:Obj):Obj {
    const p=this.plan('CreateChangeSet',request);check(this.scope().stackId===null,'FRESH_ONLY');this.observed('absence',p,p.target);
    const response=this.dispatch('CreateChangeSet',request,p,()=>{this.observed('absence',p,p.target);});
    try {
      const r=keys(response,['StackId','ChangeSetId','creationEvidence']);stackId(r.StackId,p.target);changeSetId(r.ChangeSetId,p.target);
      const evidence=this.deps.trust.verify(r.creationEvidence,'creation',digest({requestDigest:digest(request),StackId:r.StackId,ChangeSetId:r.ChangeSetId}));
      same(evidence,{request,role:p.target.role,inputDigest:digest(contentIdentity(this.deps.content()))},'CREATION_PROVENANCE');
      this.creation=frozen({StackId:r.StackId!,ChangeSetId:r.ChangeSetId!,request,creationEvidence:r.creationEvidence!,operationId:p.id});return this.creation!;
    } catch {return this.freeze(p.id,'CREATION_BIND_FAILED');}
  }
  execute(request:Obj):Obj {
    let operationId:string|undefined;
    try {
      const p=this.plan('ExecuteChangeSet',request);operationId=p.id;check(this.creation,'MISSING_CREATION_PROVENANCE');
      const s=this.scope();check(s.stackId===this.creation.StackId && s.changeSetId===this.creation.ChangeSetId,'NEW_IDS_CHANGED');
      const provenance=this.deps.trust.verify(this.creation.creationEvidence,'creation',digest({requestDigest:digest(this.creation.request),StackId:this.creation.StackId,ChangeSetId:this.creation.ChangeSetId}));same(provenance,{request:this.creation.request,role:p.target.role,inputDigest:digest(contentIdentity(this.deps.content()))},'CREATION_PROVENANCE');
      const creation=this.deps.journal.operation(this.creation.operationId as string).at(-1);check(creation?.state==='ACCEPTED','CREATION_JOURNAL');
      const target={...p.target,stackId:s.stackId};const review=this.observed('review',p,target);check(review.creationRequestDigest===digest(this.creation.request),'CREATION_PROVENANCE');
      inspectChangeSet(this.deps.transport,s,p.expected.changes,32,this.fault);
      const before=()=>{const current=this.observed('review',p,target);check(current.creationRequestDigest===digest(this.creation!.request),'CREATION_PROVENANCE');inspectChangeSet(this.deps.transport,this.scope(),p.expected.changes,32,this.fault);};
      const result=this.dispatch('ExecuteChangeSet',request,p,before,this.creation.operationId as string);
      namedTerminalEvidence(this.deps.transport,s,'CREATE_COMPLETE',this.deps.content(),p.expected.terminal,this.fault);
      this.fault('POSTCHECK');const terminal=this.observed('terminal',p,target);check(terminal.status==='CREATE_COMPLETE','CREATE_TERMINAL');
      this.verified(p.id,terminal);this.verified(this.creation.operationId as string,terminal);return result;
    } catch(e) {if(e instanceof Stop && ['UNCERTAIN','OUTCOME_UNCERTAIN','REJECTED_BEFORE_SEND'].includes(e.reason))throw e;const reason=e instanceof Stop?e.reason:'EXECUTION_STOP';if(operationId && this.deps.journal.operation(operationId).length)return this.freeze(operationId,reason);if(this.creation)return this.freeze(this.creation.operationId as string,reason);this.frozenState=true;throw e;}
  }
}
