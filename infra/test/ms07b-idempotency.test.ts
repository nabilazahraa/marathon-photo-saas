import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B completed operation independently reverified and returned without redispatch',()=>{
  const f=fixture();f.recover();const restart=new m.Recovery(f.deps,f.scope);assert.equal(restart.reconcile('RollbackStack',f.requests.RollbackStack,f.target),'VERIFIED_NO_REDISPATCH');assert.equal(f.mutations().length,1);
  f.requests.RollbackStack.ClientRequestToken='new-token';assert.throws(()=>restart.reconcile('RollbackStack',f.requests.RollbackStack,f.target));assert.equal(f.mutations().length,1);
});
test('MS07B uncertain result retained; restart reconciliation never assumes zero prior delivery',()=>{
  const f=fixture();f.setOutcome('UNCERTAIN');assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'UNCERTAIN');
  const restart=new m.Recovery(f.deps,f.scope);assert.equal(restart.reconcile('RollbackStack',f.requests.RollbackStack,f.target),'VERIFIED_NO_REDISPATCH');assert.equal(f.mutations().length,1);
});
test('MS07B exact request/token provider-proof redelivery versus changed/reused token and missing proof',()=>{
  const f=fixture();f.setOutcome('UNCERTAIN');assert.throws(()=>f.recover());const restart=new m.Recovery(f.deps,f.scope);const request=f.requests.RollbackStack;
  assert.throws(()=>restart.redeliver('RollbackStack',request,{}));assert.equal(f.mutations().length,1);
  const proof=f.sign('provider-idempotency',m.digest({operation:'RollbackStack',requestDigest:m.digest(request),tokenDigest:m.digest(request.ClientRequestToken),operationId:'synthetic-RollbackStack'}),{sameRequest:true,stableToken:true,deliveryGuarantee:'EXACT_SAME_LOGICAL_OPERATION'});
  const changed={...request,ClientRequestToken:'changed-token'};assert.throws(()=>restart.redeliver('RollbackStack',changed,proof));assert.equal(f.mutations().length,1);
  f.setOutcome('ACCEPTED');restart.redeliver('RollbackStack',request,proof);assert.equal(f.mutations().length,2);assert.deepEqual(f.mutations()[0]!.request,f.mutations()[1]!.request);assert.equal(f.journal.read().filter(r=>r.state==='INTENT').length,1);
});
test('MS07B uncertainty cannot be retried as a new logical operation or on a stale generation',()=>{
  const f=fixture();f.setOutcome('UNCERTAIN');assert.throws(()=>f.recover());const restart=new m.Recovery(f.deps,f.scope);assert.throws(()=>restart.recover('UPDATE_FAILED',f.requests.RollbackStack),/OPERATION_ALREADY_RECORDED/);assert.equal(f.mutations().length,1);
  f.setGeneration(2);assert.throws(()=>restart.reconcile('RollbackStack',f.requests.RollbackStack,f.target));assert.equal(f.mutations().length,1);
});

test('MS07B independent regression S04 accepted CREATE provenance survives a new session',()=>{
  const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();const restart=new m.FreshCreate(f.deps,f.scope);restart.resumeCreation('synthetic-CreateChangeSet');f.sealPlan('ExecuteChangeSet');restart.execute(f.requests.ExecuteChangeSet);assert.equal(f.mutations().length,2);
});
test('MS07B independent regression S03 rejected-before-send identical proof-based retry is explicit',()=>{
  const f=fixture();f.setOutcome('REJECTED_BEFORE_SEND');assert.throws(()=>f.recover(),/REJECTED_BEFORE_SEND/);const request=f.requests.RollbackStack;
  const proof=f.sign('provider-idempotency',m.digest({operation:'RollbackStack',requestDigest:m.digest(request),tokenDigest:m.digest(request.ClientRequestToken),operationId:'synthetic-RollbackStack'}),{sameRequest:true,stableToken:true,deliveryGuarantee:'EXACT_SAME_LOGICAL_OPERATION'});
  f.setOutcome('ACCEPTED');new m.Recovery(f.deps,f.scope).redeliver('RollbackStack',request,proof);assert.equal(f.mutations().length,2);assert.equal(f.journal.read().filter(r=>r.state==='INTENT').length,1);
});
test('MS07B independent regression S05 changed current status prevents identical redelivery',()=>{
  for(const op of ['RollbackStack','ContinueUpdateRollback'] as const){const f=fixture(m.STACKS[0],op);f.setOutcome('UNCERTAIN');assert.throws(()=>f.recover());
    (f.observed.before as m.Obj).status='CREATE_FAILED';f.sealReads();const request=f.requests[op];
    const proof=f.sign('provider-idempotency',m.digest({operation:op,requestDigest:m.digest(request),tokenDigest:m.digest(request.ClientRequestToken),operationId:'synthetic-'+op}),{sameRequest:true,stableToken:true,deliveryGuarantee:'EXACT_SAME_LOGICAL_OPERATION'});
    assert.throws(()=>new m.Recovery(f.deps,f.scope).redeliver(op,request,proof),/REDELIVERY_PRECHECK_FAILED/);assert.equal(f.mutations().length,1);}
});

test('MS07B uncertain EXECUTE supports journal-bound parent resume, proof-redelivery and full reconciliation',()=>{
  for(const retry of [false,true]){const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();f.setOutcome('UNCERTAIN');assert.throws(()=>f.execute(),/UNCERTAIN/);const restart=new m.FreshCreate(f.deps,f.scope);restart.resumeCreation('synthetic-CreateChangeSet');const request=f.requests.ExecuteChangeSet;
    if(retry){const proof=f.sign('provider-idempotency',m.digest({operation:'ExecuteChangeSet',requestDigest:m.digest(request),tokenDigest:m.digest(request.ClientRequestToken),operationId:'synthetic-ExecuteChangeSet'}),{sameRequest:true,stableToken:true,deliveryGuarantee:'EXACT_SAME_LOGICAL_OPERATION'});f.setOutcome('ACCEPTED');restart.redeliver('ExecuteChangeSet',request,proof);}
    assert.equal(restart.reconcile('ExecuteChangeSet',request,{...f.target,stackId:f.stackId}),'VERIFIED_NO_REDISPATCH');assert.equal(f.journal.operation('synthetic-CreateChangeSet').at(-1)!.state,'VERIFIED');assert.equal(f.mutations().length,retry?3:2);}
});
test('MS07B failed reconciliation after previously verified completion persists FROZEN',()=>{
  const f=fixture();f.recover();(f.observed.terminal as m.Obj).drift='MODIFIED';f.sealReads();assert.throws(()=>new m.Recovery(f.deps,f.scope).reconcile('RollbackStack',f.requests.RollbackStack,f.target),/RECONCILIATION_POSTCHECK_FAILED/);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');
});

test('MS07B lost CREATE response requires authenticated exact returned-ID provenance before reconciliation',()=>{
  const f=fixture(m.STACKS[0],'CreateChangeSet');f.setOutcome('UNCERTAIN');assert.throws(()=>f.create(),/UNCERTAIN/);const request=f.requests.CreateChangeSet;const restart=new m.FreshCreate(f.deps,f.scope);
  assert.throws(()=>restart.reconcile('CreateChangeSet',request,{...f.target,stackId:f.stackId}),/CREATION_RECONCILIATION_PROVENANCE_REQUIRED/);assert.equal(f.journal.read().at(-1)!.state,'UNCERTAIN');
  const evidence=f.sign('creation',m.digest({requestDigest:m.digest(request),StackId:f.stackId,ChangeSetId:f.changeSetId}),{request,role:f.target.role,inputDigest:m.digest(m.contentIdentity(f.content))});
  assert.throws(()=>restart.reconcileCreation(request,{StackId:f.stackId,ChangeSetId:f.changeSetId,creationEvidence:{}}));assert.equal(f.mutations().length,1);
  restart.reconcileCreation(request,{StackId:f.stackId,ChangeSetId:f.changeSetId,creationEvidence:evidence});f.bind();f.setOutcome('ACCEPTED');f.sealPlan('ExecuteChangeSet');restart.execute(f.requests.ExecuteChangeSet);assert.equal(f.mutations().length,2);assert.equal(f.journal.read().filter(r=>r.state==='INTENT').length,2);
});

test('MS07B independent QA Q01 signed expected state cannot widen closed reconciliation terminal',()=>{
  for(const op of ['RollbackStack','ContinueUpdateRollback','ExecuteChangeSet'] as const){const f=fixture(m.STACKS[0],op==='ExecuteChangeSet'?'CreateChangeSet':op);
    if(op==='ExecuteChangeSet'){f.create();f.setOutcome('UNCERTAIN');assert.throws(()=>f.execute());}else{f.setOutcome('UNCERTAIN');assert.throws(()=>f.recover());}
    const wrong=op==='ExecuteChangeSet'?'UPDATE_ROLLBACK_COMPLETE':'CREATE_COMPLETE';(f.expected.terminal as m.Obj).status=wrong;(f.observed.terminal as m.Obj).status=wrong;f.sealReads();f.sealPlan(op);
    const restart=new m.Recovery(f.deps,f.scope);assert.throws(()=>restart.reconcile(op,f.requests[op],op==='ExecuteChangeSet'?{...f.target,stackId:f.stackId}:f.target),/RECONCILIATION_POSTCHECK_FAILED/);assert.equal(f.journal.operation('synthetic-'+op).at(-1)!.state,'FROZEN');assert.equal(f.mutations().length,op==='ExecuteChangeSet'?2:1);
  }
});
