import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B recovery exact shapes and status-specific terminal acceptance across seven stacks',()=>{
  for(const name of m.STACKS)for(const op of ['RollbackStack','ContinueUpdateRollback'] as const){const f=fixture(name,op);f.recover();assert.equal(f.mutations().length,1);
    const expected=op==='RollbackStack'?{StackName:f.stackId,RoleARN:f.target.role,RetainExceptOnCreate:false,ClientRequestToken:'synthetic-rollback-token'}:{StackName:f.stackId,RoleARN:f.target.role,ClientRequestToken:'synthetic-continue-token'};
    assert.deepEqual(f.mutations()[0]!.request,expected);assert.deepEqual(f.callOrder,[op,'DescribeStacks','DescribeStackEvents','DescribeStackResources','GetTemplate']);assert.equal(f.journal.read().at(-1)!.state,'VERIFIED');}
});
test('MS07B all 23 service statuses plus absent/unknown/changed explicitly bounded',()=>{
  const allowed:Record<string,string>={UPDATE_FAILED:'RollbackStack',UPDATE_ROLLBACK_FAILED:'ContinueUpdateRollback'};
  assert.equal(m.STATUSES.length,23);for(const status of [...m.STATUSES,null,undefined,'UNKNOWN','UPDATE_FAILED_CHANGED']) {
    const decision=m.statusDecision(status);if(typeof status==='string' && allowed[status])assert.equal(decision,allowed[status]);else {const f=fixture();assert.throws(()=>f.recovery.recover(status,f.requests.RollbackStack),/RECOVERY_STOP/);assert.equal(f.mutations().length,0);}}
});
test('MS07B recovery retention asymmetry and all skips/force/unknown defaults rejected',()=>{
  for(const op of ['RollbackStack','ContinueUpdateRollback'] as const){const f=fixture(m.STACKS[0],op);const good=f.requests[op];m.mutationShape(op,good,f.scope());
    for(const [key,value] of Object.entries({ResourcesToSkip:[],ForceRollback:false,Force:false,DisableRollback:false,DeploymentConfig:{},RoleARN:'unapproved'}))assert.throws(()=>m.mutationShape(op,{...good,[key]:value},f.scope()));
    if(op==='ContinueUpdateRollback')for(const v of [false,true,null])assert.throws(()=>m.mutationShape(op,{...good,RetainExceptOnCreate:v},f.scope()));
    else {const r=clone(good);delete r.RetainExceptOnCreate;assert.throws(()=>m.mutationShape(op,r,f.scope()));assert.throws(()=>m.mutationShape(op,{...good,RetainExceptOnCreate:true},f.scope()));}}
});
test('MS07B postcheck fault preserves original operation and freezes all subsequent mutation',()=>{
  const f=fixture();f.setHook(w=>{if(w==='POSTCHECK'){(f.observed.terminal as m.Obj).drift='MODIFIED';f.sealReads();}});
  assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);assert.equal(f.journal.read().at(-1)!.state,'FROZEN');assert.throws(()=>f.recover());assert.equal(f.mutations().length,1);
});
