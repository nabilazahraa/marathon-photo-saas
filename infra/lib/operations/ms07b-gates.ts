import { check, keys, text, integer, digest, same, Obj, Mutation, frozen } from './ms07b-contract';
import { EvidenceVerifier, verifyContent } from './ms07b-provenance';
import { Target, target, tags, parameters } from './ms07b-target';
export interface Plan {
  id:string; target:Target; releaseHead:string; templatePolicyDigest:string; content:Obj;
  requests:Partial<Record<Mutation,Obj>>; expected:Obj; optionalTags:unknown[]; client:Obj;
}
export const GATE_NAMES=['independentReview','independentQA','hostedCI','exactHeadHuman','ownerOnly','operationApproval',
  'F2Lifecycle','snapshotAuthorization','sharedRoleDisposition','costDeadlineNotification'] as const;
export interface GateVerifier { verify(operation:Mutation,request:Obj,content:unknown): Plan }
export class AuthenticatedGates implements GateVerifier {
  constructor(private readonly trust:EvidenceVerifier,private readonly envelope:()=>unknown,
    private readonly approvedAccount:string,private readonly expectedClient:Obj,private readonly expectedReleaseHead:string) {text(expectedReleaseHead,/^[a-f0-9]{40}$/);}
  verify(operation:Mutation,request:Obj,content:unknown): Plan {
    const p=this.trust.verify(this.envelope(),'plan','MS07B');
    keys(p,['id','target','releaseHead','templatePolicyDigest','content','requests','expected','optionalTags','client','gates']);
    check(p.releaseHead===this.expectedReleaseHead,'RELEASE_HEAD');
    text(p.id,/^[a-zA-Z0-9-]{1,128}$/);text(p.releaseHead,/^[a-f0-9]{40}$/);text(p.templatePolicyDigest,/^[a-f0-9]{64}$/);
    const t=target(p.target,this.approvedAccount,operation==='CreateChangeSet' || operation==='ExecuteChangeSet');
    same(p.client,this.expectedClient,'CLIENT_PIN');verifyContent(content,p.content);
    const c=keys(content,['template','assets','parameters','tags','templateURL']);
    check(Array.isArray(p.optionalTags),'OPTIONAL_TAGS');tags(c.tags,p.optionalTags);parameters(c.parameters,t);
    const requests=keys(p.requests,[],['CreateChangeSet','ExecuteChangeSet','RollbackStack','ContinueUpdateRollback']);
    check(Object.hasOwn(requests,operation),'OPERATION_NOT_APPROVED');same(request,requests[operation],'REQUEST_NOT_APPROVED');
    const gate=keys(p.gates,GATE_NAMES);
    const binding={operation,target:p.target,releaseHead:p.releaseHead,templatePolicyDigest:p.templatePolicyDigest,
      requestDigest:digest(request),contentDigest:digest(p.content),planId:p.id,
      normativePlanDigest:digest(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='gates')))};
    for(const name of GATE_NAMES) { const b=this.trust.verify(gate[name],'gate:'+name,digest(binding));keys(b,['decision']);
      const valid=name==='F2Lifecycle'?['EXACT_OPERATION_AUTHORIZED_F2_REMAINS_OPEN']:name==='sharedRoleDisposition'?['EXACT_OPERATION_RISK_ACCEPTED','RELEASED_MS08_ALTERNATIVE']:['EXACT_OPERATION_AUTHORIZED'];
      check(valid.includes(b.decision as string),'GATE_DECISION'); }
    keys(p.expected,['absence','before','review','terminal','changes']);
    return frozen({...p,target:t}) as unknown as Plan;
  }
}
export function planRequest(p:Plan,operation:Mutation): Obj { const r=p.requests[operation];check(r,'OPERATION_NOT_APPROVED');return r; }
