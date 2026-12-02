import {after} from 'node:test';
import {createHash} from 'node:crypto';
import {fixture,m,test,assert,clone,fs,path} from './ms07b-targets.test';
interface Variant {variant_id:string;operation:string;fault_window:string;original_status?:string}
interface Historical {historical_id:string;historical_case_canonical_sha256:string;proposed_variants:Variant[]}
const docs=path.resolve(__dirname,'../../../docs/exec-plans');
const trace=JSON.parse(fs.readFileSync(path.join(docs,'p3-002-ms07/adapter-acceptance-traceability.json'),'utf8')) as {historical_cases:Historical[];QA_DOC_01_requirements:{id:string}[];historical_source_sha256:string};
const historicalBytes=fs.readFileSync(path.join(docs,'p3-002-ms03-proposal-v2/workflow-acceptance-cases.json'));
const historical=JSON.parse(historicalBytes.toString()) as {cases:{id:string}[]};
const sha=(b:Uint8Array)=>createHash('sha256').update(b).digest('hex');
const results:unknown[]=[];const qa:unknown[]=[];
function refusal(fn:()=>unknown,reason:RegExp):string {let actual='';try{fn();}catch(e){actual=e instanceof Error?e.message:'NON_ERROR';}assert.match(actual,reason);return actual;}
function gateFault(f:ReturnType<typeof fixture>,mode='missing'):void {
  const env=f.envelope();const body=env.body as m.Obj;const gates=body.gates as m.Obj;
  if(mode==='missing')delete gates.operationApproval;else (gates.operationApproval as m.Obj).context='other-operation';
  f.setEnvelope(f.sign('plan','MS07B',body));
}
function executeRecovery(id:string,v:Variant,name:m.Stack):{f:ReturnType<typeof fixture>;reason:string} {
  const op=v.operation==='ContinueUpdateRollback'?'ContinueUpdateRollback':'RollbackStack';const f=fixture(name,op);const req=f.requests[op];
  if(id==='REC-UPDATE-OK'||id==='REC-CONTINUE-OK'){f.recover();assert.equal(f.mutations().length,1);return {f,reason:'VERIFIED'};}
  if(id.startsWith('REC-STATUS-')){const reason=refusal(()=>f.recovery.recover(v.original_status,req),/^RECOVERY_STOP$/);assert.equal(f.mutations().length,0);return {f,reason};}
  const n=Number(id.slice(-2));let expected=/^FIELDS$/;
  switch(n){
    case 1:delete req.RoleARN;break;
    case 2:req.RoleARN=String(req.RoleARN)+'-other';expected=/^RECOVERY_BINDING$/;break;
    case 3:(f.target as unknown as m.Obj).account='999999999999';expected=/^TARGET_SCOPE$/;break;
    case 4:(f.target as unknown as m.Obj).region='us-west-2';expected=/^TARGET_SCOPE$/;break;
    case 5:(f.target as unknown as m.Obj).partition='aws-cn';expected=/^TARGET_SCOPE$/;break;
    case 6:(f.target as unknown as m.Obj).name='SecurityFoundation';expected=/^TARGET_NAME$/;break;
    case 7:(f.target as unknown as m.Obj).name='MarathonPhotoDev';expected=/^TARGET_NAME$/;break;
    case 8:(f.target as unknown as m.Obj).name=name+'Extra';expected=/^TARGET_NAME$/;break;
    case 9:(f.observed.before as m.Obj).stackId=f.stackId.replace(/1$/,'9');f.sealReads();expected=/^READBACK_STACK_ID$/;break;
    case 10:{let reads=0;f.setHook(w=>{if(w==='BEFORE_READ'&&++reads===2){(f.observed.before as m.Obj).status='UPDATE_COMPLETE';f.sealReads();}});expected=/^RECOVERY_STATUS$/;break;}
    case 11:(f.observed.before as m.Obj).baseline=null;f.sealReads();expected=/^STRING$/;break;
    case 12:(f.observed.before as m.Obj).census=[];f.sealReads();expected=/^RESOURCE_CENSUS$/;break;
    case 13:(f.observed.before as m.Obj).retained=null;f.sealReads();expected=/^READBACK_CENSUS_ARRAY$/;break;
    case 14:f.setExclusive(false);expected=/^CUSTODY_GENERATION$/;break;
    case 15:break;
    case 16:expected=/^EVIDENCE_CONTEXT$/;break;
    case 17:req.RetainExceptOnCreate=true;expected=op==='RollbackStack'?/^RETENTION$/:/^FIELDS$/;break;
    case 18:delete req.RetainExceptOnCreate;if(op==='RollbackStack')break;f.sealPlan(op);f.recover();assert.equal(f.mutations().length,1);return {f,reason:'VERIFIED_VALID_OMISSION'};
    case 19:req.ResourcesToSkip=[];break;
    case 20:req.ForceRollback=false;break;
    case 21:req.Orphan=true;break;
    case 22:req.DatabaseDeletionProtection=false;break;
    case 23:req.SkipFinalSnapshot=true;break;
    case 24:{const env=f.envelope();const body=env.body as m.Obj;delete (body.gates as m.Obj).snapshotAuthorization;f.setEnvelope(f.sign('plan','MS07B',body));const reason=refusal(()=>f.recover(),/^FIELDS$/);assert.equal(f.mutations().length,0);return {f,reason};}
    case 25:req.TeardownSuccessfulProducer=true;break;
    case 26:f.setOutcome('UNCERTAIN');expected=/^UNCERTAIN$/;break;
    case 27:{f.setOutcome('UNCERTAIN');refusal(()=>f.recover(),/^UNCERTAIN$/);req.ClientRequestToken='changed-retry-token';f.sealPlan(op);const restart=new m.Recovery(f.deps,f.scope);const reason=refusal(()=>restart.recover(op==='RollbackStack'?'UPDATE_FAILED':'UPDATE_ROLLBACK_FAILED',req),/^OPERATION_ALREADY_RECORDED$/);assert.equal(f.mutations().length,1);return {f,reason};}
    case 28:{const plan=f.gates.verify(op,req,f.content);f.journal.append({operationId:plan.id,targetDigest:m.digest(f.target),generation:1,requestDigest:m.digest({...req,ClientRequestToken:'different-original-request'}),inputDigest:m.digest(m.contentIdentity(f.content)),tokenDigest:m.digest(req.ClientRequestToken),gateDigest:m.digest(plan),custodyDigest:m.digest(f.custody.current(f.target)),state:'INTENT',detailDigest:m.digest({syntheticPriorOwnership:true})});expected=/^OPERATION_ALREADY_RECORDED$/;break;}
    case 29:f.setHook(w=>{if(w==='POSTCHECK'){((f.observed.terminal as m.Obj).census as m.Obj[])[0]!.ownerStackId=f.stackId.replace(/1$/,'9');f.sealReads();}});expected=/^RESOURCE_OWNER$/;break;
    case 30:f.client.reviewedClientDigest='0'.repeat(64);expected=/^CLIENT_PIN$/;break;
    default:throw new Error('UNMAPPED_RECOVERY_CASE');
  }
  if(n!==30)f.sealPlan(op);
  if(n===15||n===16)gateFault(f,n===15?'missing':'other');
  const reason=refusal(()=>f.recover(),expected);const occurred=[26,29].includes(n)?1:0;assert.equal(f.mutations().length,occurred);
  refusal(()=>f.recover(),/./);assert.equal(f.mutations().length,occurred);return {f,reason};
}
function executeCreate(id:string,v:Variant,name:m.Stack):{f:ReturnType<typeof fixture>;reason:string} {
  const f=fixture(name,'CreateChangeSet');
  if(id==='CS-FRESH-OK'){f.create();f.execute();assert.equal(f.mutations().length,2);return {f,reason:'VERIFIED'};}
  const n=Number(id.slice(-2));const stage=v.fault_window;const execute=stage!=='BEFORE_CREATE' && stage!=='CREATE_OUTCOME_UNCERTAIN';
  if(n===17) {
    f.setTransform((call,b)=>{if(call.operation==='CreateChangeSet'){const response=b.response as m.Obj;response.creationEvidence=f.sign('creation',m.digest({requestDigest:m.digest(call.request),StackId:f.stackId,ChangeSetId:f.changeSetId}),{request:{...call.request,RoleARN:f.target.role+'-wrong'},role:f.target.role+'-wrong',inputDigest:m.digest(m.contentIdentity(f.content))});}return b;});
    const reason=refusal(()=>f.create(),/^CREATION_BIND_FAILED$/);assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');return {f,reason};
  }
  if(stage==='AFTER_CREATE_BIND' && [18,19].includes(n)) {
    f.setTransform((call,b)=>{if(call.operation==='CreateChangeSet'){const response=b.response as m.Obj;response[n===18?'StackId':'ChangeSetId']=n===18?f.stackId.replace(/1$/,'9'):f.changeSetId.replace(/2$/,'9');}return b;});
    const reason=refusal(()=>f.create(),/^CREATION_BIND_FAILED$/);assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');return {f,reason};
  }
  if(execute)f.create();
  const op=execute?'ExecuteChangeSet':'CreateChangeSet';f.sealPlan(op);const req=f.requests[op];let expected=/^FIELDS$/;let direct:(()=>unknown)|undefined;
  switch(n){
    case 1:(f.target as unknown as m.Obj).account='999999999999';f.sealPlan(op);expected=/^TARGET_SCOPE$/;break;
    case 2:(f.target as unknown as m.Obj).region='us-west-2';f.sealPlan(op);expected=/^TARGET_SCOPE$/;break;
    case 3:(f.target as unknown as m.Obj).partition='aws-cn';f.sealPlan(op);expected=/^TARGET_SCOPE$/;break;
    case 4:(f.target as unknown as m.Obj).name=name+'Extra';f.sealPlan(op);expected=/^TARGET_NAME$/;break;
    case 5:delete f.readEnvelopes.absence;expected=/^OBJECT$/;break;
    case 6:case 7:(f.observed.absence as m.Obj).result=n===6?'EXISTING_CONFLICTING_ROLE':'EXISTING_NO_ROLE';f.sealReads();expected=/^ABSENCE_NOT_PROVED$/;break;
    case 8:f.content.template=f.content.template.replace('synthetic-offline-0','altered-offline-0');expected=/^CONTENT_IDENTITY$/;break;
    case 9:f.content.template+=' ';expected=/^CONTENT_IDENTITY$/;break;
    case 10:f.content.parameters.push({ParameterKey:'Unapproved',ParameterValue:'synthetic'});f.sealPlan(op);expected=/^PARAMETER_SCHEMA$/;break;
    case 11:f.content.tags.splice(0,1);f.sealPlan(op);expected=/^TAG_MISSING$/;break;
    case 12:f.content.tags[0]!.Value='production';f.sealPlan(op);expected=/^TAG_VALUE$/;break;
    case 13:{// Removal of an independently sealed optional tag is a content change, even behind identical references.
      f.optionalTags.push({Key:'synthetic-reviewed-optional',Value:'offline'});f.content.tags.push({Key:'synthetic-reviewed-optional',Value:'offline'});f.sealPlan(op);f.content.tags.pop();expected=/^CONTENT_IDENTITY$/;break;}
    case 14:if(execute){req.ChangeSetName=f.changeSetId.replace(/2$/,'9');f.sealPlan(op);expected=/^EXECUTE_BINDING$/;}else{f.setBound(null,f.changeSetId);expected=/^CREATE_TARGET$/;}break;
    case 15:f.setOutcome('UNCERTAIN');expected=/^UNCERTAIN$/;break;
    case 16:delete req.RoleARN;f.sealPlan(op);break;
    case 17:(f.observed.review as m.Obj).role=f.target.role+'-other';f.sealReads();expected=/^READBACK_ROLE$/;break;
    case 18:f.setBound(f.stackId.replace(/1$/,'9'),f.changeSetId);expected=/^EXECUTE_BINDING$/;break;
    case 19:f.setBound(f.stackId,f.changeSetId.replace(/2$/,'9'));expected=/^EXECUTE_BINDING$/;break;
    case 20:f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,StackId:f.stackId.replace(/1$/,'9')}:b);expected=/^CHANGESET_STATE$/;break;
    case 21:f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,Status:'FAILED'}:b);expected=/^CHANGESET_STATE$/;break;
    case 22:f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,ExecutionStatus:'OBSOLETE'}:b);expected=/^CHANGESET_STATE$/;break;
    case 23:f.setPageSize(1);f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,NextToken:null}:b);expected=/^CHANGESET_CONTENT$/;break;
    case 24:case 25:case 26:case 27:case 28:
      if(execute){f.setTransform((call,b)=>{if(call.operation==='DescribeChangeSet'){const ch=(b.Changes as m.Obj[])[0]!;if(n===24)ch.action='Remove';if(n===25)ch.replacement='True';if(n===26)ch.replacement='Conditional';if(n===27)ch.imported=true;if(n===28)ch.nested=true;}return b;});expected=/^UNREVIEWED_CHANGE$/;}
      else {req[n===27?'ImportExistingResources':'IncludeNestedStacks']=true;f.sealPlan(op);expected=/^CREATE_CONSTANT$/;}break;
    case 29:if(execute){f.setTransform((call,b)=>{if(call.operation==='DescribeChangeSet')(b.Changes as m.Obj[])[0]!.propertiesDigest='0'.repeat(64);return b;});expected=/^CHANGESET_CONTENT$/;}else{f.content.template=f.content.template.replace('synthetic-offline-0','unreviewed-property');expected=/^CONTENT_IDENTITY$/;}break;
    case 30:(f.observed.review as m.Obj).role=f.target.role+'-conflict';f.sealReads();expected=/^READBACK_ROLE$/;break;
    case 31:f.transport.describeStacks({StackName:f.stackId});direct=()=>new m.FreshCreate(f.deps,f.scope).execute(req);expected=/^MISSING_CREATION_PROVENANCE$/;break;
    case 32:f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,RoleARN:f.target.role}:b);break;
    case 33:f.setExclusive(false);expected=/^CUSTODY_GENERATION$/;break;
    case 34:f.setGeneration(2);expected=/^CUSTODY_GENERATION$/;break;
    case 35:gateFault(f,execute?'other':'missing');expected=execute?/^EVIDENCE_CONTEXT$/:/^FIELDS$/;break;
    case 36:(f.observed.review as m.Obj).stackId=f.stackId.replace(/1$/,'9');f.sealReads();expected=/^READBACK_STACK_ID$/;break;
    case 37:req.OnStackFailure='DELETE';f.sealPlan(op);expected=/^CREATE_CONSTANT$/;break;
    case 38:req.DisableRollback=false;f.sealPlan(op);break;
    case 39:req.RetainExceptOnCreate=true;f.sealPlan(op);expected=/^EXECUTE_BINDING$/;break;
    case 40:f.setHook(w=>{if(w==='BEFORE_EXECUTE_OR_RECOVERY_DISPATCH')f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,ChangeSetId:f.changeSetId.replace(/2$/,'9')}:b);});expected=/^CHANGESET_STATE$/;break;
    case 41:f.setTransform((call,b)=>call.operation==='DescribeChangeSet'?{...b,Changes:[],NextToken:null}:b);expected=/^NO_CHANGE_STOP$/;break;
    case 42:((f.observed.review as m.Obj).protection as m.Obj).termination=true;f.sealReads();expected=/^READBACK_BASELINE$/;break;
    case 43:(f.observed[execute?'review':'absence'] as m.Obj).bootstrapVersion=33;f.sealReads();expected=/^INTEGER$/;break;
    case 44:f.setOutcome('UNCERTAIN');expected=/^UNCERTAIN$/;break;
    case 45:req.AutomaticFailedStackDelete=true;f.sealPlan(op);break;
    case 46:if(execute){direct=()=>new m.FreshCreate(f.deps,f.scope).execute(req);expected=/^MISSING_CREATION_PROVENANCE$/;}else{(f.observed.absence as m.Obj).result='REVIEW_IN_PROGRESS_UNPROVEN';f.sealReads();expected=/^ABSENCE_NOT_PROVED$/;}break;
    default:throw new Error('UNMAPPED_CREATE_CASE');
  }
  const reason=refusal(direct??(()=>execute?f.freshSession.execute(req):f.freshSession.create(req)),expected);
  const count=(execute?1:0)+([15,44].includes(n)?1:0);assert.equal(f.mutations().length,count);
  if([15,44].includes(n)){refusal(direct??(()=>execute?f.freshSession.execute(req):f.freshSession.create(req)),/./);assert.equal(f.mutations().length,count);}
  return {f,reason};
}
function unsupported(id:string,name:m.Stack):{f:ReturnType<typeof fixture>;reason:string}{
  const f=fixture(name,'CreateChangeSet');const n=Number(id.slice(-2));let reason:string;
  if(n===1||n===2)reason=refusal(()=>m.readShape('GetTemplateSummary' as m.Read,n===1?{TemplateBody:'synthetic'}:{TemplateURL:'https://example.invalid/t'},f.scope()),/^UNSUPPORTED_READ$/);
  else if(n===11)reason=refusal(()=>m.mutationShape('CreateStack' as m.Mutation,{StackName:name},f.scope()),/^UNSUPPORTED_OPERATION$/);
  else if(n===12)reason=refusal(()=>f.recovery.recover('CDK_ROLLBACK_WRAPPER',{}),/^RECOVERY_STOP$/);
  else reason=refusal(()=>f.freshSession.create({...f.requests.CreateChangeSet,UnsupportedClientPath:['','', '', 'import-adoption','orphan','hotswap','nested','garbage-collection','account-wide-enumeration','new-inspection-API','toolkit-fallback'][n]!}),/^REQUEST_NOT_APPROVED$/);
  assert.equal(f.transport.recorded().length,0);return {f,reason};
}
test('MS07B traceability authentic source100 canonical rows and independent 156 variant/1092 instance inventory',()=>{
  assert.equal(trace.historical_source_sha256,'5ee87fc5820d35de0bbf8e5749c40eb7bba99fdf02173d4cbc4737216ed0acdb');
  assert.equal(sha(Buffer.from(historicalBytes.toString('utf8').replace(/\r\n/g,'\n'))),'fc4d08afe6bd44ccf70d4f3dfb40155f808439d0b6473221c7c3919042204ddc');assert.equal(historical.cases.length,100);assert.equal(trace.historical_cases.length,100);
  assert.equal(trace.historical_cases.reduce((n,c)=>n+c.proposed_variants.length,0),156);
  for(const row of trace.historical_cases){const original=historical.cases.find(c=>c.id===row.historical_id);assert.ok(original);assert.equal(m.digest(original),row.historical_case_canonical_sha256);}
});
for(const row of trace.historical_cases)for(const variant of row.proposed_variants)for(const name of m.STACKS){
  test('MS07B HIST '+variant.variant_id+' '+name,()=>{
    const {f,reason}=row.historical_id.startsWith('REC-')?executeRecovery(row.historical_id,variant,name):row.historical_id.startsWith('CS-')?executeCreate(row.historical_id,variant,name):unsupported(row.historical_id,name);
    const mutations=f.mutations();
    // Independent four-operation field oracle; never derived from the adapter planner.
    for(const call of mutations){const r=call.request;if(call.operation==='RollbackStack'){assert.deepEqual(Object.keys(r).sort(),['StackName','RoleARN','RetainExceptOnCreate','ClientRequestToken'].sort());assert.equal(r.RetainExceptOnCreate,false);}
      if(call.operation==='ContinueUpdateRollback')assert.deepEqual(Object.keys(r).sort(),['StackName','RoleARN','ClientRequestToken'].sort());
      if(call.operation==='ExecuteChangeSet')assert.deepEqual(Object.keys(r).sort(),['StackName','ChangeSetName','ClientRequestToken','RetainExceptOnCreate'].sort());
      if(call.operation==='CreateChangeSet'){assert.equal(r.ChangeSetType,'CREATE');assert.equal(r.IncludeNestedStacks,false);assert.equal(r.ImportExistingResources,false);assert.equal(r.OnStackFailure,'DO_NOTHING');}
      assert.equal(Object.hasOwn(r,'ResourcesToSkip'),false);assert.equal(Object.hasOwn(r,'ForceRollback'),false);
    }
    results.push({source_id:row.historical_id,source_case_sha256:row.historical_case_canonical_sha256,variant:variant.variant_id,stack:name,window:variant.fault_window,
      verdict:'PASS',reason,mutations:mutations.map(c=>c.operation),call_order:f.callOrder,request_shapes:mutations.map(c=>({operation:c.operation,fields:Object.keys(c.request).sort()}))});
  });
}
const qaIds=['QA-DOC-01-RB-RETENTION','QA-DOC-01-CONTINUE-FIELDS','QA-DOC-01-CREATE-STOP','QA-DOC-01-POST-FAULT','QA-DOC-01-RECOVERY-TERMINAL','QA-DOC-01-FRESH-BEFORE','QA-DOC-01-FRESH-AFTER','QA-DOC-01-FRESH-COMPLETE','QA01-IDEMPOTENCY','QA01-CUSTODY','QA01-POSTREAD','QA01-PROVENANCE','QA01-PAGINATION','QA01-GATES','QA01-REQUEST','QA-DOC-01-SEVEN-STACK-WINDOWS','QA-DOC-01-STATUS-ENUMERATION','QA-DOC-01-BASELINE-MEANING','QA-DOC-01-UPDATE-SEPARATE'];
for(const [index,id] of qaIds.entries())test('MS07B QA '+id,()=>{
  assert.ok(trace.QA_DOC_01_requirements.some(r=>r.id===id));
  for(const name of m.STACKS){
    if([0,1,2,3,4,8,9,10,13,14,15,16,17,18].includes(index)){
      const f=fixture(name,index===1?'ContinueUpdateRollback':'RollbackStack');
      if(index===2||index===16){refusal(()=>f.recovery.recover('CREATE_FAILED',f.requests.RollbackStack),/^RECOVERY_STOP$/);assert.equal(f.mutations().length,0);}
      else if(index===8){f.recover();assert.equal(new m.Recovery(f.deps,f.scope).reconcile('RollbackStack',f.requests.RollbackStack,f.target),'VERIFIED_NO_REDISPATCH');assert.equal(f.mutations().length,1);}
      else if(index===9){f.setGeneration(2);refusal(()=>f.recover(),/^CUSTODY_GENERATION$/);assert.equal(f.mutations().length,0);}
      else if(index===13){gateFault(f);refusal(()=>f.recover(),/^FIELDS$/);assert.equal(f.mutations().length,0);}
      else if(index===14||index===18){f.requests.RollbackStack[index===18?'ChangeSetType':'ForceRollback']=index===18?'UPDATE':false;f.sealPlan();refusal(()=>f.recover(),/^FIELDS$/);assert.equal(f.mutations().length,0);}
      else if(index===3||index===4||index===10){f.setFault('POSTCHECK');refusal(()=>f.recover(),/^INJECTED_POSTCHECK$/);assert.equal(f.mutations().length,1);}
      else if(index===17){(f.observed.before as m.Obj).baseline=null;f.sealReads();refusal(()=>f.recover(),/^STRING$/);assert.equal(f.mutations().length,0);}
      else if(index===15){f.setHook(w=>{if(w==='AFTER_CLAIM_BEFORE_SEND')f.setGeneration(2);});refusal(()=>f.recover(),/^OUTCOME_UNCERTAIN$/);assert.equal(f.mutations().length,0);}
      else {f.recover();assert.equal(f.mutations().length,1);}
    }else{
      const f=fixture(name,'CreateChangeSet');f.create();
      if(index===11){f.content.assets[0]!.bytes='tampered';f.sealPlan('ExecuteChangeSet');refusal(()=>f.freshSession.execute(f.requests.ExecuteChangeSet),/^CREATION_PROVENANCE$/);assert.equal(f.mutations().length,1);}
      else {if(index===12)f.setPageSize(2);f.execute();assert.equal(f.mutations().length,2);}
    }
  }
  qa.push({id,verdict:'PASS',executed_stacks:7});
});
after(()=>{
  fs.mkdirSync(path.join(process.cwd(),'.tools'),{recursive:true});
  fs.writeFileSync(path.join(process.cwd(),'.tools/ms07b-acceptance-execution.json'),JSON.stringify({historical_instances:results.length,expected_historical_instances:1092,results,QA_DOC_01:qa},null,2)+'\n');
});
