import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B custody atomic one-use claims, competing writer, stale generation and same-operator reacquisition',()=>{
  const f=fixture();const input:m.ClaimInput={target:f.target,operationId:'synthetic-claim',operation:'RollbackStack',requestDigest:m.digest(f.requests.RollbackStack),intentDigest:'1'.repeat(64),authorizationDigest:'2'.repeat(64)};
  const claim=f.custody.claim(input);f.custody.consume(claim,input,()=>{});assert.equal(f.claims(),1);assert.throws(()=>f.custody.consume(claim,input,()=>{}),/CUSTODY_ATOMIC_CONSUME/);
  f.setGeneration(2);assert.throws(()=>f.custody.current(f.target),/CUSTODY_GENERATION/);f.setGeneration(3);assert.throws(()=>f.custody.consume(claim,input,()=>{}));
  const g=fixture();g.setExclusive(false);assert.throws(()=>g.recover());assert.equal(g.mutations().length,0);
});
test('MS07B all authenticated gate dimensions: missing, tampered, revoked, expired, mismatched and truthy boolean',()=>{
  for(const gate of m.GATE_NAMES)for(const mode of ['missing','boolean','signature','context','expired','revoked']){
    const f=fixture();const envelope=f.envelope();const body=envelope.body as m.Obj;const gates=body.gates as m.Obj;const item=gates[gate] as m.Obj;
    if(mode==='missing')delete gates[gate];if(mode==='boolean')gates[gate]=true;
    if(mode==='signature')item.signature='0'.repeat(64);if(mode==='context')item.context='mismatch';
    if(mode==='expired')f.setClock(2001);if(mode==='revoked')f.revoked.add(String(item.id));
    f.setEnvelope(f.sign('plan','MS07B',body));assert.throws(()=>f.recover(),Error,gate+'/'+mode);assert.equal(f.mutations().length,0);
  }
});
test('MS07B gate/current custody is checked again inside the atomic transport boundary',()=>{
  const f=fixture();let checks=0;f.setHook(w=>{if(w==='BEFORE_READ' && ++checks===3)f.setExclusive(false);});assert.throws(()=>f.recover());assert.equal(f.mutations().length,0);
});

test('MS07B independent regression S01 durable freeze survives new plan, token and session',()=>{
  const f=fixture();f.setFault('POSTCHECK');assert.throws(()=>f.recover());f.setFault(null);
  const e=f.envelope();const p=e.body as m.Obj;p.id='synthetic-second-operation';
  f.setEnvelope(f.sign('plan','MS07B',p));
  // Reissue every gate for the second exact plan; persistent FROZEN still blocks it.
  const binding={operation:'RollbackStack',target:p.target,releaseHead:p.releaseHead,templatePolicyDigest:p.templatePolicyDigest,requestDigest:m.digest((p.requests as m.Obj).RollbackStack),contentDigest:m.digest(p.content),planId:p.id,normativePlanDigest:m.digest(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='gates')))};
  for(const name of m.GATE_NAMES)(p.gates as m.Obj)[name]=f.sign('gate:'+name,m.digest(binding),{decision:name==='F2Lifecycle'?'EXACT_OPERATION_AUTHORIZED_F2_REMAINS_OPEN':name==='sharedRoleDisposition'?'EXACT_OPERATION_RISK_ACCEPTED':'EXACT_OPERATION_AUTHORIZED'});
  f.setEnvelope(f.sign('plan','MS07B',p));const restart=new m.Recovery(f.deps,f.scope);assert.throws(()=>restart.recover('UPDATE_FAILED',f.requests.RollbackStack),/JOURNAL_REQUIRES_RECONCILIATION/);assert.equal(f.mutations().length,1);
});
test('MS07B independent regression S02 gate expiry inside consume stops final dispatch',()=>{
  const f=fixture();const original=f.authority.consume;f.authority.consume=(claim,input)=>{const ok=original(claim,input);f.setClock(3000);return ok;};assert.throws(()=>f.recover());assert.equal(f.mutations().length,0);
});
test('MS07B independent regression S08 atomic competing claims exclude the second current writer',()=>{
  const f=fixture();const a:m.ClaimInput={target:f.target,operationId:'writer-a',operation:'RollbackStack',requestDigest:'1'.repeat(64),intentDigest:'2'.repeat(64),authorizationDigest:'3'.repeat(64)};
  const claim=f.custody.claim(a);assert.throws(()=>f.custody.claim({...a,operationId:'writer-b'}),/SYNTHETIC_CAS_BUSY/);f.custody.consume(claim,a,()=>{});assert.equal(f.claims(),1);
});
test('MS07B independent regression S10 every normative plan field is covered by independent gate envelopes',()=>{
  for(const field of ['expected','optionalTags','client']){const f=fixture();const p=f.envelope().body as m.Obj;
    if(field==='expected')((p.expected as m.Obj).terminal as m.Obj).baseline='0'.repeat(64);
    if(field==='optionalTags')p.optionalTags=[{Key:'synthetic-new',Value:'unreviewed'}];if(field==='client')(p.client as m.Obj).reviewedClientDigest='0'.repeat(64);
    f.setEnvelope(f.sign('plan','MS07B',p));assert.throws(()=>f.recover());assert.equal(f.mutations().length,0);}
});

test('MS07B exact configured release HEAD rejects a fully authenticated approval for a different release',()=>{
  const f=fixture();const p=f.envelope().body as m.Obj;p.releaseHead='a'.repeat(40);
  const binding={operation:'RollbackStack',target:p.target,releaseHead:p.releaseHead,templatePolicyDigest:p.templatePolicyDigest,requestDigest:m.digest((p.requests as m.Obj).RollbackStack),contentDigest:m.digest(p.content),planId:p.id,normativePlanDigest:m.digest(Object.fromEntries(Object.entries(p).filter(([k])=>k!=='gates')))};
  for(const name of m.GATE_NAMES)(p.gates as m.Obj)[name]=f.sign('gate:'+name,m.digest(binding),{decision:name==='F2Lifecycle'?'EXACT_OPERATION_AUTHORIZED_F2_REMAINS_OPEN':name==='sharedRoleDisposition'?'EXACT_OPERATION_RISK_ACCEPTED':'EXACT_OPERATION_AUTHORIZED'});
  f.setEnvelope(f.sign('plan','MS07B',p));assert.throws(()=>f.recover(),/RELEASE_HEAD/);assert.equal(f.mutations().length,0);
});
