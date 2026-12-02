import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B coherent complete multipage inspection and exact rereview before execute',()=>{
  const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();f.setPageSize(8);f.execute();assert.equal(f.transport.recorded().filter(c=>c.operation==='DescribeChangeSet').length,15);assert.equal(f.mutations().length,2);
});
test('MS07B pagination rejects token repeats/cycles, missing pages, stale identities, changed status, no changes and exhaustion',()=>{
  for(const mode of ['repeat','cycle','missing','identity','stale','status','empty','duplicate','replacement','unknown-role']){
    const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();f.setPageSize(4);let pages=0;
    f.setTransform((call,b)=>{if(call.operation!=='DescribeChangeSet')return b;pages++;
      if(mode==='repeat')b.NextToken='repeat';if(mode==='cycle')b.NextToken=pages%2?'p0':'p4';
      if(mode==='missing'&&pages===1)b.NextToken=null;
      if(mode==='identity')b.StackId=String(b.StackId)+'different';if(mode==='stale'&&pages>1)b.ContentDigest='0'.repeat(64);
      if(mode==='status')b.ExecutionStatus='OBSOLETE';if(mode==='empty'){b.Changes=[];b.NextToken=null;}
      if(mode==='duplicate'&&pages>1)(b.Changes as m.Obj[])[0]!.logicalId='SyntheticResource0';
      if(mode==='replacement')(b.Changes as m.Obj[])[0]!.replacement='Conditional';if(mode==='unknown-role')b.RoleARN=f.target.role;return b;});
    assert.throws(()=>f.execute(),Error,mode);assert.equal(f.mutations().length,1);assert.throws(()=>f.execute());assert.equal(f.mutations().length,1);
  }
  const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();f.setPageSize(1);assert.throws(()=>m.inspectChangeSet(f.transport,f.scope(),f.expected.changes,2),/PAGE_EXHAUSTION/);
});
test('MS07B page fault windows prevent execution after original creation',()=>{
  for(const window of ['EACH_PAGE','BETWEEN_PAGES']){const f=fixture(m.STACKS[0],'CreateChangeSet');f.create();f.setPageSize(2);f.setFault(window);assert.throws(()=>f.execute());assert.equal(f.mutations().length,1);}
});

test('MS07B named event pagination positive and cycle/coherence/exhaustion refusals',()=>{
  for(const mode of ['positive','cycle','identity','stale','exhaustion']){const f=fixture();let page=0;f.setTransform((call,b)=>{if(call.operation!=='DescribeStackEvents')return b;page++;
    const event={StackId:mode==='identity'?'wrong':f.stackId,EventId:'event-'+page,Timestamp:mode==='stale'&&page>1?'2026-12-03T00:00:00Z':'2026-12-02T00:00:00Z',ResourceStatus:'UPDATE_ROLLBACK_COMPLETE'};
    return {StackEvents:[event],...(mode==='positive'&&page===2?{}:{NextToken:mode==='cycle'?'repeated':'page'+page})};});
    if(mode==='positive'){f.recover();assert.equal(page,2);assert.equal(f.journal.read().at(-1)!.state,'VERIFIED');}
    else{assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');}}
});
test('MS07B bounded polling permits reviewed in-progress then terminal; rejects exhaustion and direct read mismatches',()=>{
  for(const mode of ['positive','exhaustion','role','resource','template']){const f=fixture();let polls=0;f.setTransform((call,b)=>{
    if(call.operation==='DescribeStacks'){polls++;const s=(b.Stacks as m.Obj[])[0]!;if(mode==='exhaustion'||mode==='positive'&&polls===1)s.StackStatus='UPDATE_ROLLBACK_IN_PROGRESS';if(mode==='role')s.RoleARN='unapproved';}
    if(mode==='resource'&&call.operation==='DescribeStackResources')(b.StackResources as m.Obj[]).pop();if(mode==='template'&&call.operation==='GetTemplate')b.TemplateBody='{"Resources":{}}';return b;});
    if(mode==='positive'){f.recover();assert.equal(polls,2);}else{assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');}}
});
