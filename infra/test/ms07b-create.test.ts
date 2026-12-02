import {fixture,m,test,assert,clone} from './ms07b-targets.test';
test('MS07B fresh CREATE: exact independent requests, call order, two authorized mutations, full readback',()=>{
  for(const name of m.STACKS){const f=fixture(name,'CreateChangeSet');f.create();f.execute();
    assert.deepEqual(f.mutations().map(x=>x.operation),['CreateChangeSet','ExecuteChangeSet']);
    const c=f.mutations()[0]!.request;assert.deepEqual(Object.keys(c).sort(),['StackName','RoleARN','ChangeSetName','ChangeSetType','ClientToken','Tags','IncludeNestedStacks','ImportExistingResources','OnStackFailure','TemplateURL','Parameters',...(['MarathonPhotoDevApplication','MarathonPhotoDevProcessing'].includes(name)?['Capabilities']:[])].sort());
    assert.equal(c.RoleARN,`arn:aws:iam::123456789012:role/cdk-hnb659fds-cfn-exec-role-123456789012-us-east-1`);assert.equal(c.ChangeSetType,'CREATE');assert.equal(c.OnStackFailure,'DO_NOTHING');
    assert.deepEqual(f.mutations()[1]!.request,{StackName:f.stackId,ChangeSetName:f.changeSetId,ClientRequestToken:'synthetic-execute-token',RetainExceptOnCreate:false});
    assert.deepEqual(f.callOrder,['CreateChangeSet','DescribeChangeSet','DescribeChangeSet','DescribeChangeSet','ExecuteChangeSet','DescribeStacks','DescribeStackEvents','DescribeStackResources','GetTemplate']);
    assert.deepEqual(f.journal.read().map(x=>x.state),['INTENT','ACCEPTED','INTENT','ACCEPTED','VERIFIED','VERIFIED']);}
});
test('MS07B CREATE forbids every unknown/default/type field independently of signed approval',()=>{
  const f=fixture(m.STACKS[0],'CreateChangeSet');const good=f.requests.CreateChangeSet;
  for(const [key,value] of Object.entries({RoleARN:null,TemplateBody:'x',ChangeSetType:'UPDATE',ImportExistingResources:true,IncludeNestedStacks:true,OnStackFailure:'DELETE',DisableRollback:false,ResourcesToImport:[],NotificationARNs:[],Capabilities:[]})) {
    const r={...good,[key]:value};assert.throws(()=>m.mutationShape('CreateChangeSet',r,f.scope()));}
  for(const k of Object.keys(good)){const r=clone(good);delete r[k];assert.throws(()=>m.mutationShape('CreateChangeSet',r,f.scope()));}
});
test('MS07B content/provenance rejects stable reference altered bytes, parameters, tags, asset versions',()=>{
  for(const field of ['template','asset','version','parameters','tags']) {const f=fixture(m.STACKS[0],'CreateChangeSet');
    if(field==='template')f.content.template+=' ';
    if(field==='asset')f.content.assets[0]!.bytes+=' altered';if(field==='version')f.content.assets[0]!.version='other';
    if(field==='parameters')f.content.parameters[0]!.ParameterValue='999999999999';if(field==='tags')f.content.tags[0]!.Value='other';
    assert.throws(()=>f.freshSession.create(f.requests.CreateChangeSet),/CONTENT_IDENTITY/);assert.equal(f.mutations().length,0);}
});
test('MS07B authenticated gate revalidation at final dispatch prevents revocation and changed custody',()=>{
  for(const window of ['BEFORE_EXECUTE_OR_RECOVERY_DISPATCH','AFTER_CLAIM_BEFORE_SEND']){
    const f=fixture(m.STACKS[0],'CreateChangeSet');f.setHook(w=>{if(w===window)f.setClock(3000);});assert.throws(()=>f.create());assert.equal(f.mutations().length,0);
    const g=fixture(m.STACKS[0],'CreateChangeSet');g.setHook(w=>{if(w===window)g.setGeneration(2);});assert.throws(()=>g.create());assert.equal(g.mutations().length,0);}
});

test('MS07B approved exact raw input cannot widen closed no-transform/macro template contract',()=>{
  for(const mode of ['top','inline','short-inline','macro-resource']){const f=fixture(m.STACKS[0],'CreateChangeSet');const value=JSON.parse(f.content.template);
    if(mode==='top')value.Transform='AWS::Include';if(mode==='inline')value.Resources.SyntheticResource0.Properties.Nested={['Fn::Transform']:{Name:'AWS::Include',Parameters:{Location:'synthetic-reference'}}};if(mode==='short-inline')value.Resources.SyntheticResource0.Properties.Nested={Transform:{Name:'AWS::Include',Parameters:{Location:'synthetic-reference'}}};if(mode==='macro-resource')value.Resources.SyntheticResource0.Type='AWS::CloudFormation::Macro';f.content.template=JSON.stringify(value);
    assert.throws(()=>m.contentIdentity(f.content));assert.throws(()=>f.create());assert.equal(f.mutations().length,0);
  }
});
