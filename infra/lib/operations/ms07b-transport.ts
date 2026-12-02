import { check, keys, text, same, digest, frozen, Obj, Mutation, Read } from './ms07b-contract';
import { Target, stackId, changeSetId, token, tags, parameters } from './ms07b-target';
import { Custody, ClaimInput } from './ms07b-custody';
import { EvidenceVerifier } from './ms07b-provenance';
export interface Scope {target:Target;stackId:string|null;changeSetId:string|null;optionalTags:unknown[];parameters:unknown;tags:unknown;templateURL:string}
export function mutationShape(operation:Mutation,value:unknown,s:Scope):Obj {
  let r:Obj;
  if(operation==='CreateChangeSet') {
    const iam=['MarathonPhotoDevApplication','MarathonPhotoDevProcessing'].includes(s.target.name);
    r=keys(value,['StackName','RoleARN','ChangeSetName','ChangeSetType','ClientToken','Tags','IncludeNestedStacks','ImportExistingResources','OnStackFailure','TemplateURL','Parameters',...(iam?['Capabilities']:[])]);
    check(s.stackId===null && s.changeSetId===null && r.StackName===s.target.name,'CREATE_TARGET');
    check(r.RoleARN===s.target.role && r.ChangeSetType==='CREATE' && r.IncludeNestedStacks===false && r.ImportExistingResources===false && r.OnStackFailure==='DO_NOTHING','CREATE_CONSTANT');
    text(r.ChangeSetName,/^[A-Za-z][-A-Za-z0-9]{0,127}$/);token(r.ClientToken);
    if(iam)same(r.Capabilities,['CAPABILITY_NAMED_IAM'],'CAPABILITIES');
    tags(r.Tags,s.optionalTags);parameters(r.Parameters,s.target);same(r.Tags,s.tags,'TAG_BINDING');same(r.Parameters,s.parameters,'PARAMETER_BINDING');check(r.TemplateURL===s.templateURL,'TEMPLATE_URL');
  } else if(operation==='ExecuteChangeSet') {
    r=keys(value,['StackName','ChangeSetName','ClientRequestToken','RetainExceptOnCreate']);
    check(r.RetainExceptOnCreate===false && r.StackName===s.stackId && r.ChangeSetName===s.changeSetId,'EXECUTE_BINDING');
    stackId(r.StackName,s.target);changeSetId(r.ChangeSetName,s.target);token(r.ClientRequestToken);
  } else if(operation==='RollbackStack' || operation==='ContinueUpdateRollback') {
    r=keys(value,['StackName','RoleARN','ClientRequestToken',...(operation==='RollbackStack'?['RetainExceptOnCreate']:[])]);
    check(r.StackName===s.stackId && r.RoleARN===s.target.role,'RECOVERY_BINDING');stackId(r.StackName,s.target);token(r.ClientRequestToken);
    if(operation==='RollbackStack')check(r.RetainExceptOnCreate===false,'RETENTION');
  } else throw new Error('UNSUPPORTED_OPERATION');
  return frozen(r);
}
export function readShape(operation:Read,value:unknown,s:Scope):Obj {
  let r:Obj;
  if(operation==='DescribeStacks') {r=keys(value,['StackName']);check(r.StackName===(s.stackId??s.target.name),'READ_TARGET');}
  else if(operation==='DescribeStackEvents') {r=keys(value,['StackName'],['NextToken']);stackId(r.StackName,s.target);check(r.StackName===s.stackId,'READ_TARGET');}
  else if(operation==='DescribeStackResources') {r=keys(value,['StackName']);stackId(r.StackName,s.target);check(r.StackName===s.stackId,'READ_TARGET');}
  else if(operation==='GetTemplate') {r=keys(value,['StackName','TemplateStage']);stackId(r.StackName,s.target);check(r.StackName===s.stackId && ['Original','Processed'].includes(r.TemplateStage as string),'READ_TEMPLATE');}
  else if(operation==='DescribeChangeSet') {r=keys(value,['StackName','ChangeSetName','IncludePropertyValues'],['NextToken']);stackId(r.StackName,s.target);changeSetId(r.ChangeSetName,s.target);check(r.StackName===s.stackId && r.ChangeSetName===s.changeSetId && r.IncludePropertyValues===true,'READ_CHANGESET');}
  else throw new Error('UNSUPPORTED_READ');
  if(Object.hasOwn(r,'NextToken'))text(r.NextToken,/^[A-Za-z0-9+/=_-]{1,1024}$/);
  return frozen(r);
}
export type Outcome='ACCEPTED'|'REJECTED_BEFORE_SEND'|'UNCERTAIN';
export interface Recorded {operation:Mutation|Read; request:Obj}
export interface Permit {claim:unknown;input:ClaimInput;revalidate:()=>void;finalCheck:()=>void}
/* Only a credential-free scripted recorder is implemented. It cannot contact AWS. */
export class RecordingTransport {
  readonly mode='OFFLINE_RECORDING_ONLY';
  private readonly calls:Recorded[]=[];
  constructor(private readonly scope:()=>Scope,private readonly custody:Custody,private readonly trust:EvidenceVerifier,
    private readonly fixture:(call:Recorded)=>unknown) {}
  recorded():readonly Recorded[] {return frozen(this.calls);}
  private mutation(operation:Mutation,request:unknown,permit:Permit):Obj {
    const r=mutationShape(operation,request,this.scope());
    same(permit.input.target,this.scope().target,'PERMIT_TARGET');
    check(permit.input.operation===operation && permit.input.requestDigest===digest(r),'PERMIT_REQUEST');
    this.custody.consume(permit.claim,permit.input,permit.revalidate);
    permit.finalCheck();
    const call=frozen({operation,request:r});this.calls.push(call);
    const b=this.trust.verify(this.fixture(call),'transport',digest(call));keys(b,['outcome','response']);
    check(['ACCEPTED','REJECTED_BEFORE_SEND','UNCERTAIN'].includes(b.outcome as string),'TRANSPORT_OUTCOME');return frozen(b);
  }
  private read(operation:Read,request:unknown):Obj {
    const call=frozen({operation,request:readShape(operation,request,this.scope())});this.calls.push(call);
    return this.trust.verify(this.fixture(call),'read:'+operation,digest(call));
  }
  createChangeSet(r:unknown,p:Permit):Obj{return this.mutation('CreateChangeSet',r,p);}
  executeChangeSet(r:unknown,p:Permit):Obj{return this.mutation('ExecuteChangeSet',r,p);}
  rollbackStack(r:unknown,p:Permit):Obj{return this.mutation('RollbackStack',r,p);}
  continueUpdateRollback(r:unknown,p:Permit):Obj{return this.mutation('ContinueUpdateRollback',r,p);}
  describeStacks(r:unknown):Obj{return this.read('DescribeStacks',r);}
  describeStackEvents(r:unknown):Obj{return this.read('DescribeStackEvents',r);}
  describeStackResources(r:unknown):Obj{return this.read('DescribeStackResources',r);}
  getTemplate(r:unknown):Obj{return this.read('GetTemplate',r);}
  describeChangeSet(r:unknown):Obj{return this.read('DescribeChangeSet',r);}
}
