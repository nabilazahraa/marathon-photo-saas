import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B stage readback schema: ownership, retention, snapshots, policies, runtime, producers and baseline mismatches freeze',()=>{
  for(const field of ['stackId','role','status','census','retained','snapshots','policies','protection','imports','exports','drift','producers','runtime','tags','template','baseline','remediation','bootstrapVersion','generation']){
    const f=fixture();f.setHook(w=>{if(w==='POSTCHECK'){(f.observed.terminal as m.Obj)[field]=null;f.sealReads();}});assert.throws(()=>f.recover(),Error,field);assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);
  }
});
test('MS07B stale, denied, missing and unverified readback authorities fail closed',()=>{
  for(const mode of ['missing','tamper','expired','revoked']){const f=fixture();const env=f.readEnvelopes.before as m.Obj;
    if(mode==='missing')delete f.readEnvelopes.before;if(mode==='tamper')env.signature='0'.repeat(64);if(mode==='expired')f.setClock(2001);if(mode==='revoked')f.revoked.add(String(env.id));
    assert.throws(()=>f.recover());assert.equal(f.mutations().length,0);
  }
});
test('MS07B every post-dispatch interruption remains occurred/uncertain and forbids subsequent mutation',()=>{
  for(const window of ['AFTER_SEND_BEFORE_RESPONSE','AFTER_RESPONSE_BEFORE_SEAL','DURING_POLL','POSTCHECK']){const f=fixture();f.setFault(window);assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.ok(['UNCERTAIN','FROZEN'].includes(f.journal.read().at(-1)!.state));}
});

test('MS07B private malformed named template bytes are sanitized and freeze prior dispatch',()=>{
  const f=fixture();const marker='PRIVATE_SYNTHETIC_TEMPLATE_MARKER';f.setTransform((call,b)=>call.operation==='GetTemplate'?{TemplateBody:marker}:b);
  assert.throws(()=>f.recover(),(e:unknown)=>e instanceof m.Stop&&e.reason==='TEMPLATE_READ_JSON'&&!e.message.includes(marker));assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');
});
