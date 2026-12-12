import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { Doc } from './ms06-integration-model';
import { p4008BoundaryCharacters } from './p4-008-accepted';
import { p4012BoundaryCharacters } from './p4-012-accepted';

const root=resolve(__dirname,'../../..');
const json=(p:string):any=>JSON.parse(readFileSync(resolve(root,p),'utf8').replace(/^\uFEFF/,''));
const arr=(v:any):any[]=>Array.isArray(v)?v:[v];
const stable=(v:any):any=>Array.isArray(v)?v.map(stable):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])])):v;
const hash=(v:any):string=>createHash('sha256').update(JSON.stringify(stable(v))).digest('hex');
export const glob=(pattern:string,value:string,action=false):boolean=>{
  const re=[...pattern].map(c=>c==='*'?'.*':c==='?'?'.':c.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('');
  return new RegExp('^'+re+'$',action?'i':'').test(value);
};
const supported=new Set(['StringEquals','ArnEquals','StringNotEquals','ArnNotEquals','StringLike','ArnLike','Null','ForAllValues:ArnEquals','Bool','NumericLessThan']);
export function conditions(entries:Doc,context:Doc):boolean {
  for(const [op,keys] of Object.entries(entries) as [string,Doc][]){assert.ok(supported.has(op),'unsupported condition '+op);
    for(const [key,wanted] of Object.entries(keys)) {
      const actualKey=Object.keys(context).find(k=>k.toLowerCase()===key.toLowerCase());const present=actualKey!==undefined;
      const values=present?arr(context[actualKey!]).map(String):[],expected=arr(wanted).map(String);
      if(op==='Null'){if((!present)!==(expected[0]==='true'))return false;}
      else if(op==='ForAllValues:ArnEquals'){if(!values.every(v=>expected.includes(v)))return false;}
      else if(['StringNotEquals','ArnNotEquals'].includes(op)){if(values.some(v=>expected.includes(v)))return false;}
      else if(!present)return false;
      else if(['StringEquals','ArnEquals','Bool'].includes(op)){if(!values.some(v=>expected.includes(v)))return false;}
      else if(op==='NumericLessThan'){if(!values.some(v=>expected.some(e=>Number(v)<Number(e))))return false;}
      else if(!values.some(v=>expected.some(p=>glob(p,v))))return false;
    }
  }return true;
}
function principal(pattern:any,who:string):boolean {
  if(pattern==='*')return true;
  const values=typeof pattern==='string'?[pattern]:[...arr(pattern.AWS??[]),...arr(pattern.Service??[])];
  return values.some((p:string)=>p==='*'||p===who||(/:iam::\d{12}:root$/.test(p)&&who.startsWith(p.replace(/root$/,''))));
}
export function decision(statements:Doc[],action:string,resource:string,context:Doc={},who?:string):Doc {
  const matched=statements.flatMap((s,i)=>{
    assert.ok(['Allow','Deny'].includes(s.Effect));assert.ok(!s.NotAction&&!s.NotResource&&!s.NotPrincipal,'unsupported policy construct');
    for(const op of Object.keys(s.Condition??{}))assert.ok(supported.has(op),'unsupported condition '+op);
    if(!arr(s.Action).some(a=>glob(a,action,true))||(s.Resource!==undefined&&!arr(s.Resource).some(r=>glob(r,resource)))||
      (s.Principal!==undefined&&(who===undefined||!principal(s.Principal,who)))||!conditions(s.Condition??{},context))return [];
    return [{sid:s.Sid??'statement-'+i,effect:s.Effect}];
  });
  const deny=matched.some(s=>s.effect==='Deny'),allow=matched.some(s=>s.effect==='Allow');
  return {allowed:!deny&&allow,decision:deny?'EXPLICIT_DENY':allow?'ALLOW':'IMPLICIT_DENY',matched};
}
export function resolver(T:Doc,fixture={account:'000000000000',region:'us-east-1',partition:'aws'}):(v:any)=>any {
  const union:Doc=Object.assign({},...Object.values(T).map(t=>t.Resources)),exports:Doc={};
  for(const t of Object.values(T) as Doc[])for(const o of Object.values(t.Outputs??{}) as Doc[])if(o.Export)exports[o.Export.Name]=o.Value;
  const pseudos:Doc={'AWS::AccountId':fixture.account,'AWS::Region':fixture.region,'AWS::Partition':fixture.partition,Qualifier:'hnb659fds',ApprovedDeploymentPrincipalArn:`arn:${fixture.partition}:iam::${fixture.account}:role/SyntheticOperator`};
  const arn=(service:string,name:string,region=fixture.region)=>`arn:${fixture.partition}:${service}:${region}:${fixture.account}:${name}`;
  function physical(id:string):string{const r=union[id];assert.ok(r,'unknown physical resource '+id);const p=r.Properties;
    if(r.Type==='AWS::S3::Bucket')return value(p.BucketName);
    if(r.Type==='AWS::SecretsManager::Secret')return arn('secretsmanager','secret:'+p.Name+'-Ab12Cd');
    if(r.Type==='AWS::IAM::Role')return p.RoleName;
    if(r.Type==='AWS::Logs::LogGroup')return p.LogGroupName;
    if(r.Type==='AWS::SQS::Queue')return `https://sqs.${fixture.region}.amazonaws.com/${fixture.account}/${p.QueueName}`;
    if(r.Type==='AWS::Lambda::Function')return p.FunctionName;
    if(r.Type==='AWS::RDS::DBInstance')return p.DBInstanceIdentifier;
    if(r.Type==='AWS::SNS::Topic')return arn('sns',p.TopicName);
    assert.fail('unmodelled physical Ref '+r.Type);
  }
  function value(v:any):any{
    if(Array.isArray(v))return v.map(value);if(!v||typeof v!=='object')return v;
    if(v['Fn::ImportValue']){assert.ok(Object.hasOwn(exports,v['Fn::ImportValue']));return value(exports[v['Fn::ImportValue']]);}
    if(v.Ref)return Object.hasOwn(pseudos,v.Ref)?pseudos[v.Ref]:physical(v.Ref);
    if(v['Fn::Join'])return value(v['Fn::Join'][1]).join(v['Fn::Join'][0]);
    if(v['Fn::Sub']){assert.equal(typeof v['Fn::Sub'],'string');return v['Fn::Sub'].replace(/\$\{([^}]+)\}/g,(_s:string,k:string)=>{assert.ok(Object.hasOwn(pseudos,k),'unknown substitution '+k);return pseudos[k];});}
    if(v['Fn::GetAtt']){const [id,attribute]=v['Fn::GetAtt'],r=union[id];assert.ok(r);const p=r.Properties;
      if(attribute==='Arn'){
        if(r.Type==='AWS::S3::Bucket')return `arn:${fixture.partition}:s3:::`+physical(id);
        if(r.Type==='AWS::IAM::Role')return arn('iam','role'+p.Path+p.RoleName,'');
        if(r.Type==='AWS::SQS::Queue')return arn('sqs',p.QueueName);
        if(r.Type==='AWS::Logs::LogGroup')return arn('logs','log-group:'+p.LogGroupName+':*');
        if(r.Type==='AWS::Events::Rule')return arn('events','rule/'+p.Name);
        if(r.Type==='AWS::Lambda::Function')return arn('lambda','function:'+p.FunctionName);
      }if(attribute==='QueueName')return p.QueueName;assert.fail('unmodelled attribute '+id+'.'+attribute);
    }
    return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,value(x)]));
  }return value;
}
export function authorizationMatrix(T:Doc,foundation:Doc,bootstrap:Doc):Doc {
  const resolveValue=resolver(T);const union:Doc=Object.assign({},...Object.values(T).map(t=>t.Resources));
  const policies:Doc=Object.fromEntries(Object.entries(foundation.Resources).filter(([,r])=>(r as Doc).Type==='AWS::IAM::ManagedPolicy').map(([n,r])=>[n,resolveValue((r as Doc).Properties.PolicyDocument)]));
  const nameOf=(arn:any):string=>{const s=resolveValue(arn);assert.match(s,/^arn:aws:iam::000000000000:policy\/marathon-photo\/dev\//);return s.split('/').at(-1);};
  const roles:Doc={};
  for(const [id,r] of Object.entries(bootstrap.Resources) as [string,Doc][])if(r.Type==='AWS::IAM::Role')roles[id]={identity:r.Properties.ManagedPolicyArns.flatMap((a:any)=>policies[nameOf(a)].Statement),boundary:policies[nameOf(r.Properties.PermissionsBoundary)].Statement};
  for(const [id,r] of Object.entries(union) as [string,Doc][])if(r.Type==='AWS::IAM::Role'){
    const suffix=r.Properties.RoleName.replace('MarathonPhotoDev-','');assert.deepEqual(r.Properties.ManagedPolicyArns,undefined);assert.equal(nameOf(r.Properties.PermissionsBoundary),'RuntimeBoundary');
    const inline=Object.values(union).filter((p:any)=>p.Type==='AWS::IAM::Policy'&&p.Properties.Roles.some((role:any)=>role.Ref===id)) as Doc[];assert.equal(inline.length,1);
    roles[suffix]={identity:resolveValue(inline[0]!.Properties.PolicyDocument.Statement),boundary:policies.RuntimeBoundary.Statement};
  }
  assert.deepEqual(Object.keys(roles).sort(),['CloudFormationExecutionRole','DemoApi','DeploymentActionRole','FilePublishingRole','ImagePublishingRole','LookupRole','Upload','Worker'].sort());
  const cases:Doc[]=[];
  function check(group:string,role:string,action:string,resource:string,context:Doc,expected:boolean,layers?:boolean[],variant?:string[]):void {
    const r=roles[role];assert.ok(r);
    if(variant)assert.ok(['cloudformation:TagResource','cloudformation:UntagResource'].includes(action),'ablation is tagging-only');
    const omitTags=(statements:Doc[])=>statements.filter(s=>!arr(s.Action).some(a=>['cloudformation:TagResource','cloudformation:UntagResource'].includes(a)));
    const identity=variant?.[0]==='v1'?omitTags(r.identity):r.identity,boundary=variant?.[1]==='v1'?omitTags(r.boundary):r.boundary;
    const i=decision(identity,action,resource,context),b=decision(boundary,action,resource,context);const actual=i.allowed&&b.allowed;
    assert.equal(actual,expected,`${group}:${role}:${action}:${resource}`);
    if(layers){assert.equal(i.allowed,layers[0],group+' identity');assert.equal(b.allowed,layers[1],group+' boundary');}
    cases.push({id:'IAM-'+(cases.length+1),group,role,action,resource,context,layer_provenance:variant?{kind:'CONTROLLED_TAG_GRANT_ABLATION',historical_vector_layers:variant,qualification:'v1 models only absent tag grants; not a reconstructed full historical policy'}:{kind:'ACTUAL_FINAL_ATTACHED_IDENTITY_AND_BOUNDARY'},expected_effective:expected?'ALLOW':'DENY',actual_effective:actual?'ALLOW':'DENY',expected_identity:layers?(layers[0]?'ALLOW':'DENY'):'historical combined oracle only; actual layer recorded',expected_boundary:layers?(layers[1]?'ALLOW':'DENY'):'historical combined oracle only; actual layer recorded',identity:i,boundary:b,discrepancy:false});
  }
  const region={'aws:RequestedRegion':'us-east-1'},account='000000000000';
  const arn=(service:string,name:string,r='us-east-1'):string=>`arn:aws:${service}:${r}:${account}:${name}`;
  const stack=(name:string)=>arn('cloudformation','stack/'+name+'/synthetic-id');
  const exec=arn('iam','role/cdk-hnb659fds-cfn-exec-role-000000000000-us-east-1','');
  const roleArn=(name:string)=>arn('iam','role/marathon-photo/dev/MarathonPhotoDev-'+name,'');
  const boundary=arn('iam','policy/marathon-photo/dev/RuntimeBoundary','');
  const cfRole=['CreateChangeSet','CreateStack','UpdateStack','RollbackStack','ContinueUpdateRollback'];
  const cfRead=['DescribeChangeSet','ExecuteChangeSet','DeleteChangeSet','DescribeStacks','DescribeStackEvents','DescribeStackResources','GetTemplate','GetTemplateSummary'];
  const names=Object.keys(T).sort().map(n=>'MarathonPhotoDev'+n);assert.equal(names.length,7);
  for(const n of names)for(const a of [...cfRole,...cfRead]){
    const action='cloudformation:'+a,target=stack(n),ctx={...region,'cloudformation:RoleArn':exec};
    check('seven-stack-positive','DeploymentActionRole',action,target,ctx,true,[true,true]);
    for(const bad of [stack(n+'Extra'),stack(n+'-other'),target.replace(account,'111111111111'),target.replace('us-east-1','us-west-2'),target.replace('arn:aws:','arn:aws-cn:')])check('seven-stack-scope-negative','DeploymentActionRole',action,bad,ctx,false,[false,false]);
    check('seven-stack-endpoint-negative','DeploymentActionRole',action,target,{...ctx,'aws:RequestedRegion':'us-west-2'},false,[false,false]);check('seven-stack-missing-context','DeploymentActionRole',action,target,{},false,[false,false]);
    if(cfRole.includes(a))for(const bad of [undefined,exec+'-other',exec.replace(account,'111111111111'),exec.replace('us-east-1','us-west-2'),roleArn('Worker')])check('role-accepting-operation-negative','DeploymentActionRole',action,target,{...region,...(bad?{'cloudformation:RoleArn':bad}:{})},false,[false,false]);
  }
  const legacy=['DescribeStacks','DescribeStackEvents','DescribeStackResources','GetTemplate'];
  for(const n of ['MarathonPhotoDevSecurityFoundation','CDKToolkit','Unrelated','MarathonPhotoDevNetworkSecurityFoundation','MarathonPhotoDev'])for(const a of [...cfRole,...cfRead]){const expected=n==='MarathonPhotoDev'&&legacy.includes(a);check('protected-and-legacy','DeploymentActionRole','cloudformation:'+a,stack(n),{...region,'cloudformation:RoleArn':exec},expected,[expected,expected]);}
  for(const a of ['DeleteStack','SetStackPolicy','UpdateTerminationProtection','ListStacks','ListExports','ListImports','ListStackResources','CreateStackRefactor','ImportStacksToStackSet','DescribeEvents','DescribeChangeSetHooks'])for(const n of names)check('unsupported-client-path','DeploymentActionRole','cloudformation:'+a,stack(n),region,false,[false,false]);
  for(const a of ['DescribeChangeSet','ExecuteChangeSet','DeleteChangeSet'])check('changeset-authorization-is-owning-stack','DeploymentActionRole','cloudformation:'+a,arn('cloudformation','changeSet/synthetic/id'),region,false,[false,false]);
  check('inline-summary-denied','DeploymentActionRole','cloudformation:GetTemplateSummary','*',region,false,[false,false]);check('template-validation-wildcard-supported','DeploymentActionRole','cloudformation:ValidateTemplate','*',region,true,[true,true]);
  for(const a of [...cfRole,...cfRead])check('unsupported-wildcard-stack-scope','DeploymentActionRole','cloudformation:'+a,'*',{...region,'cloudformation:RoleArn':exec},false,[false,false]);
  const historic=json('docs/exec-plans/p3-002-r1-implementation-evidence/local-scope-cases.json');assert.equal(historic.length,1029);
  for(const c of historic)check('historical1029:'+c.group,'CloudFormationExecutionRole',c.action,c.resource,c.context??{},c.proposal);
  const tag=json('docs/exec-plans/p3-002-ms03-proposal-v2/tagging-authorization-cases.json');assert.equal(tag.cases.length,987);
  for(const c of tag.cases){
    const mixed=c.layers.some((x:string)=>x!=='v2');
    check('accepted987tagging:'+c.group,'DeploymentActionRole',c.action,c.resource,c.context??{},c.expected_v2,mixed?c.layers.map((x:string)=>x==='v2'):[c.expected_v2,c.expected_v2],mixed?c.layers:undefined);
    if(mixed)check('historical-ablation-request-against-actual-final-layers','DeploymentActionRole',c.action,c.resource,c.context??{},true,[true,true]);
  }
  for(const hop of ['DeploymentActionRole','CloudFormationExecutionRole'])for(const target of [exec,roleArn('Worker'),roleArn('Upload'),roleArn('DemoApi'),roleArn('Unrelated'),exec.replace(account,'111111111111')])for(const service of ['cloudformation.amazonaws.com','lambda.amazonaws.com','ecs-tasks.amazonaws.com',undefined]){
    const expected=hop==='DeploymentActionRole'?target===exec&&service==='cloudformation.amazonaws.com':target===roleArn('Worker')&&service==='lambda.amazonaws.com';check('both-PassRole-hops',hop,'iam:PassRole',target,service?{'iam:PassedToService':service}:{},expected,[expected,expected]);}
  const execution=roles.CloudFormationExecutionRole;
  for(const action of ['s3:PutBucketPolicy','lambda:CreateFunction','sqs:SetQueueAttributes','sns:SetTopicAttributes','rds:ModifyDBInstance','secretsmanager:GetSecretValue','logs:CreateLogGroup','cloudwatch:PutDashboard'])check('unsupported-wildcard-resource-scope','CloudFormationExecutionRole',action,'*',region,false,[false,true]);
  const own=(group:string,actions:string[],targets:string[],context:Doc=region):void=>{
    for(const action of actions)for(const target of targets){check(group,'CloudFormationExecutionRole',action,target,context,true,[true,true]);
      if(target!=='*')check(group+':outside-scope','CloudFormationExecutionRole',action,action.startsWith('ec2:')?target.replace(account,'111111111111'):'arn:aws:'+action.split(':')[0]+':us-east-1:000000000000:outside-approved-scope',context,false,[false,true]);
      if(!action.startsWith('iam:')){
        const regionalIdentity=['WorkerMappingTagging','network-read','network-create','owned-network-update','database-read','password-generation','log-read'].includes(group)||
          (group==='DashboardTagging-and-lifecycle'&&['cloudwatch:TagResource','cloudwatch:UntagResource','cloudwatch:ListTagsForResource'].includes(action));
        check(group+':wrong-endpoint','CloudFormationExecutionRole',action,target,{...context,'aws:RequestedRegion':'us-west-2'},false,[!regionalIdentity,false]);
      }
    }
  };
  const bucket=(id:string)=>'arn:aws:s3:::'+resolveValue({Ref:id});
  own('v1-S3',['CreateBucket','DeleteBucket','GetBucketPolicy','PutBucketPolicy','DeleteBucketPolicy','GetBucketPublicAccessBlock','PutBucketPublicAccessBlock','GetEncryptionConfiguration','PutEncryptionConfiguration','GetBucketOwnershipControls','PutBucketOwnershipControls','GetLifecycleConfiguration','PutLifecycleConfiguration','GetBucketTagging','PutBucketTagging','GetBucketLocation','GetBucketAcl','GetBucketVersioning','ListBucket','GetBucketCORS','PutBucketCORS'].map(a=>'s3:'+a),[bucket('Originals63BA965B'),bucket('Previews34B4C4F9')]);
  check('accepted-execution-prefix-broader-than-v1-not-account-bound','CloudFormationExecutionRole','s3:PutBucketPolicy',bucket('Originals63BA965B').replace(account,'111111111111'),region,true,[true,true]);
  const queues=Object.values(T.Messaging.Resources).filter((r:any)=>r.Type==='AWS::SQS::Queue').map((r:any)=>arn('sqs',r.Properties.QueueName));
  own('v1-SQS',['CreateQueue','DeleteQueue','GetQueueAttributes','GetQueueUrl','SetQueueAttributes','TagQueue','UntagQueue','ListQueueTags'].map(a=>'sqs:'+a),queues);
  const secrets=Object.values(T.Database.Resources).filter((r:any)=>r.Type==='AWS::SecretsManager::Secret').map((r:any)=>arn('secretsmanager','secret:'+r.Properties.Name+'-Ab12Cd'));
  own('v1-Secrets',['CreateSecret','DescribeSecret','GetSecretValue','PutSecretValue','UpdateSecret','DeleteSecret','TagResource','UntagResource','GetResourcePolicy'].map(a=>'secretsmanager:'+a),secrets);
  for(const s of secrets)check('secret-suffix-must-have-six-characters','CloudFormationExecutionRole','secretsmanager:GetSecretValue',s+'x',region,false,[false,true]);
  for(const [id,type,key,actions] of [['DatabaseB269D8BB','db','DBInstanceIdentifier',['CreateDBInstance','DeleteDBInstance','ModifyDBInstance']],['DatabaseSubnetGroup7D60F180','subgrp','DBSubnetGroupName',['CreateDBSubnetGroup','DeleteDBSubnetGroup','ModifyDBSubnetGroup']],['DatabaseParameters4609B2CF','pg','DBParameterGroupName',['CreateDBParameterGroup','DeleteDBParameterGroup','ModifyDBParameterGroup','ResetDBParameterGroup']]] as [string,string,string,string[]][])
    own('v1-RDS-'+type,[...actions,'AddTagsToResource','RemoveTagsFromResource','ListTagsForResource'].map(a=>'rds:'+a),[arn('rds',type+':'+T.Database.Resources[id].Properties[key])]);
  for(const s of ['outside-approved-scope','unproved-provider-snapshot'])check('unproved-snapshot-negative','CloudFormationExecutionRole','rds:CreateDBSnapshot',arn('rds','snapshot:'+s),region,false,[false,true]);
  check('existing-snapshot-prefix-capability-not-provider-contract','CloudFormationExecutionRole','rds:CreateDBSnapshot',arn('rds','snapshot:marathonphotodev-synthetic'),region,true,[true,true]);
  const functions=Object.values(T.Processing.Resources).filter((r:any)=>r.Type==='AWS::Lambda::Function').map((r:any)=>arn('lambda','function:'+r.Properties.FunctionName));
  own('v1-Lambda',['CreateFunction','DeleteFunction','GetFunction','GetFunctionConfiguration','UpdateFunctionCode','UpdateFunctionConfiguration','PutFunctionConcurrency','DeleteFunctionConcurrency','GetFunctionConcurrency','TagResource','UntagResource','ListTags'].map(a=>'lambda:'+a),functions);
  const cleanup=functions.find((x:string)=>x.endsWith('upload-cleanup'))!,worker=functions.find((x:string)=>x.endsWith('-worker'))!;
  const rule=arn('events','rule/'+T.Processing.Resources.UploadCleanupSchedule66CEE25C.Properties.Name);assert.equal(T.Processing.Resources.UploadCleanupSchedule66CEE25C.Properties.EventBusName,undefined);
  own('v1-EventBridge',['PutRule','DeleteRule','DescribeRule','RemoveTargets','ListTargetsByRule','TagResource','UntagResource','ListTagsForResource'].map(a=>'events:'+a),[rule]);
  for(const targets of [[cleanup],[cleanup,cleanup],[cleanup,worker],[worker],undefined]){const good=targets!==undefined&&targets.every(x=>x===cleanup);check('all-EventBridge-targets-exact','CloudFormationExecutionRole','events:PutTargets',rule,{...region,...(targets?{'events:TargetArn':targets}:{})},good,[good,true]);}
  for(const p of ['events.amazonaws.com','lambda.amazonaws.com','*',undefined]){const good=p==='events.amazonaws.com';check('cleanup-invoke-principal','CloudFormationExecutionRole','lambda:AddPermission',cleanup,{...region,...(p?{'lambda:Principal':p}:{})},good,[good,true]);}
  own('cleanup-resource-policy-lifecycle',['lambda:RemovePermission','lambda:GetPolicy'],[cleanup]);
  const mapping=arn('lambda','event-source-mapping:11111111-2222-4333-8444-555555555555');
  for(const fn of [worker,cleanup,undefined])for(const a of ['CreateEventSourceMapping','GetEventSourceMapping','UpdateEventSourceMapping','DeleteEventSourceMapping']){const good=fn===worker;check('mapping-function-condition','CloudFormationExecutionRole','lambda:'+a,a==='CreateEventSourceMapping'?'*':mapping,{...region,...(fn?{'lambda:FunctionArn':fn}:{})},good,[good,true]);}
  own('WorkerMappingTagging',['lambda:TagResource','lambda:UntagResource','lambda:ListTags'],[mapping,mapping.replace('11111111-2222','99999999-8888')]);
  const logs=arn('logs','log-group:'+T.Processing.Resources.WorkerLogsC1193B08.Properties.LogGroupName);
  own('v1-Logs',['CreateLogGroup','DeleteLogGroup','PutRetentionPolicy','DeleteRetentionPolicy','TagResource','UntagResource','ListTagsForResource'].map(a=>'logs:'+a),[logs]);
  const alarms=Object.values(T.Monitoring.Resources).filter((r:any)=>r.Type==='AWS::CloudWatch::Alarm').map((r:any)=>arn('cloudwatch','alarm:'+r.Properties.AlarmName));
  own('v1-Alarms',['PutMetricAlarm','DeleteAlarms','DescribeAlarms','TagResource','UntagResource','ListTagsForResource'].map(a=>'cloudwatch:'+a),alarms);
  const dashboard=arn('cloudwatch','dashboard/'+T.Monitoring.Resources.Operations993AC38D.Properties.DashboardName,'');
  own('DashboardTagging-and-lifecycle',['PutDashboard','GetDashboard','DeleteDashboards','TagResource','UntagResource','ListTagsForResource'].map(a=>'cloudwatch:'+a),[dashboard]);
  const topic=arn('sns',T.Monitoring.Resources.Alerts91F83244.Properties.TopicName);
  own('v1-SNS',['CreateTopic','DeleteTopic','GetTopicAttributes','SetTopicAttributes','TagResource','UntagResource','ListTagsForResource','Subscribe','ListSubscriptionsByTopic'].map(a=>'sns:'+a),[topic]);
  own('v1-SNS-subscription',['sns:GetSubscriptionAttributes','sns:SetSubscriptionAttributes','sns:Unsubscribe'],[topic+':11111111-2222-4333-8444-555555555555']);
  for(const n of ['Worker','DemoApi','Upload']){
    for(const a of ['CreateRole','PutRolePermissionsBoundary'])for(const b of [boundary,boundary+'-other',undefined]){const good=b===boundary;check('required-RuntimeBoundary','CloudFormationExecutionRole','iam:'+a,roleArn(n),b?{'iam:PermissionsBoundary':b}:{},good,[good,good]);}
    for(const a of ['GetRole','DeleteRole','UpdateAssumeRolePolicy','UpdateRole','TagRole','UntagRole','ListRoleTags','PutRolePolicy','GetRolePolicy','DeleteRolePolicy','ListRolePolicies','ListAttachedRolePolicies']){
      check('exact-runtime-role-path','CloudFormationExecutionRole','iam:'+a,roleArn(n),{},true,[true,true]);
      check('unauthorized-role','CloudFormationExecutionRole','iam:'+a,roleArn(n)+'-other',{},false,[false,false]);check('wrong-role-account','CloudFormationExecutionRole','iam:'+a,roleArn(n).replace(account,'111111111111'),{},false,[false,false]);
    }
    for(const a of ['ListRolePolicies','ListAttachedRolePolicies']){const good=n!=='Upload';check('RootRecoveryPolicyReads','CloudFormationExecutionRole','iam:'+a,arn('iam','role/MarathonPhotoDev-'+n,''),{},good,[good,good]);}
  }
  const regionalContext={...region,'s3:ResourceAccount':account,'s3:if-match':'synthetic-etag'};
  for(const role of ['Worker','DemoApi','Upload'])for(const action of ['s3:GetObject','s3:PutObject','s3:DeleteObject','s3:AbortMultipartUpload','s3:ListMultipartUploadParts','s3:DeleteObjectVersion','s3:ListBucket'])
    for(const [id,path] of [['Originals63BA965B','originals'],['Originals63BA965B','outside'],['Previews34B4C4F9','previews'],['Previews34B4C4F9','thumbnails']] as [string,string][]){
      const target=bucket(id)+'/'+path+'/SYNTHETIC_FIXTURE';const original=id==='Originals63BA965B'&&path==='originals',variant=id==='Previews34B4C4F9';
      const i=role==='Upload'?original&&['s3:PutObject','s3:AbortMultipartUpload','s3:ListMultipartUploadParts'].includes(action):role==='Worker'?(original&&['s3:GetObject','s3:DeleteObject','s3:AbortMultipartUpload','s3:ListMultipartUploadParts'].includes(action))||(variant&&['s3:PutObject','s3:DeleteObject'].includes(action)):false;
      const b=(original&&['s3:GetObject','s3:DeleteObject','s3:PutObject','s3:AbortMultipartUpload','s3:ListMultipartUploadParts'].includes(action))||(variant&&['s3:PutObject','s3:DeleteObject'].includes(action)); // P3-021 variant deletes
      check('runtime-storage-identity-boundary',role,action,target,regionalContext,i&&b,[i,b]);
      if(i){check('runtime-storage-foreign-account',role,action,target,{...regionalContext,'s3:ResourceAccount':'111111111111'},false,[true,false]);check('runtime-storage-wrong-region',role,action,target,{...regionalContext,'aws:RequestedRegion':'us-west-2'},false,[true,false]);}
    }
  for(const etag of [undefined,'*','synthetic-etag']){const good=etag==='synthetic-etag';const ctx={...region,'s3:ResourceAccount':account,...(etag?{'s3:if-match':etag}:{})};check('conditional-original-delete','Worker','s3:DeleteObject',bucket('Originals63BA965B')+'/originals/SYNTHETIC_FIXTURE',ctx,good,[good,good]);}
  for(const role of ['Worker','DemoApi','Upload'])for(const target of secrets){const component=target.split('/').at(-1)!.split('-')[0];const i=role==='Worker'?component==='worker':role==='DemoApi'?['app','identity','public'].includes(component!):false;check('runtime-independent-LOGIN-secrets',role,'secretsmanager:GetSecretValue',target,region,i,[i,component!=='bootstrap']);}
  for(const role of ['Worker','DemoApi','Upload'])for(const target of queues)for(const action of ['SendMessage','ReceiveMessage','DeleteMessage','ChangeMessageVisibility','GetQueueAttributes','GetQueueUrl','PurgeQueue']){
    const primary=target.endsWith(':marathon-photo-dev-processing');const i=primary&&(role==='Worker'?action!=='PurgeQueue':role==='DemoApi'&&action==='SendMessage');const b=primary&&action!=='PurgeQueue';check('runtime-queues',role,'sqs:'+action,target,region,i,[i,b]);}
  for(const action of ['CreateNetworkInterface','DeleteNetworkInterface','DescribeNetworkInterfaces','DescribeSubnets','AssignPrivateIpAddresses','UnassignPrivateIpAddresses'])for(const source of [undefined,worker,cleanup,worker+'-other']){const i=source!==worker&&source!==cleanup;check('function-origin-ENI-explicit-deny','Worker','ec2:'+action,'*',{...region,...(source?{'lambda:SourceFunctionArn':source}:{})},i,[i,true]);}
  for(const role of ['Worker','DemoApi','Upload']){check('runtime-AssumeRole',role,'sts:AssumeRole',roleArn('Upload'),{},role==='DemoApi',[role==='DemoApi',true]);check('runtime-no-identity-administration',role,'iam:CreateRole',roleArn('Unrelated'),{},false,[false,false]);}
  own('network-read',['DescribeVpcs','DescribeVpcAttribute','DescribeSubnets','DescribeRouteTables','DescribeInternetGateways','DescribeNatGateways','DescribeAddresses','DescribeSecurityGroups','DescribeSecurityGroupRules','DescribeVpcEndpoints','DescribeAvailabilityZones','DescribeNetworkInterfaces'].map(a=>'ec2:'+a),['*']);
  own('network-create',['CreateVpc','CreateSubnet','CreateRouteTable','CreateInternetGateway','AllocateAddress','CreateNatGateway','CreateSecurityGroup','CreateVpcEndpoint'].map(a=>'ec2:'+a),[arn('ec2','vpc/vpc-synthetic')]);
  own('owned-network-update',['ModifyVpcAttribute','ModifySubnetAttribute','AttachInternetGateway','DetachInternetGateway','AssociateRouteTable','DisassociateRouteTable','CreateRoute','ReplaceRoute','DeleteRoute','AuthorizeSecurityGroupIngress','AuthorizeSecurityGroupEgress','RevokeSecurityGroupIngress','RevokeSecurityGroupEgress','ModifyVpcEndpoint','DeleteVpc','DeleteSubnet','DeleteRouteTable','DeleteInternetGateway','ReleaseAddress','DeleteNatGateway','DeleteSecurityGroup','DeleteVpcEndpoints'].map(a=>'ec2:'+a),[arn('ec2','vpc/vpc-synthetic')],{...region,'aws:ResourceTag/project':'marathon-photo','aws:ResourceTag/env':'dev'});
  for(const parent of ['CreateVpc','CreateSubnet','CreateRouteTable','CreateInternetGateway','AllocateAddress','CreateNatGateway','CreateSecurityGroup','CreateVpcEndpoint',undefined]){const good=parent!==undefined;check('network-tag-on-create','CloudFormationExecutionRole','ec2:CreateTags',arn('ec2','vpc/vpc-synthetic'),{...region,'aws:RequestTag/project':'marathon-photo','aws:RequestTag/env':'dev',...(parent?{'ec2:CreateAction':parent}:{})},good,[good,true]);}
  for(const tags of [{},{'aws:RequestTag/project':'other','aws:RequestTag/env':'dev'},{'aws:RequestTag/project':'marathon-photo','aws:RequestTag/env':'production'}])check('network-required-tags-negative','CloudFormationExecutionRole','ec2:CreateTags',arn('ec2','vpc/vpc-synthetic'),{...region,'ec2:CreateAction':'CreateVpc',...tags},false,[false,true]);
  for(const tags of [{},{'aws:ResourceTag/project':'other','aws:ResourceTag/env':'dev'}])check('network-owned-tag-negative','CloudFormationExecutionRole','ec2:ModifyVpcAttribute',arn('ec2','vpc/vpc-synthetic'),{...region,...tags},false,[false,true]);
  own('database-read',['DescribeDBInstances','DescribeDBSubnetGroups','DescribeDBParameterGroups','DescribeDBParameters','DescribeEngineDefaultParameters','DescribeDBSnapshots','DescribeDBEngineVersions','DescribeOrderableDBInstanceOptions'].map(a=>'rds:'+a),['*']);
  own('password-generation',['secretsmanager:GetRandomPassword'],['*']);own('log-read',['logs:DescribeLogGroups'],['*']);
  for(const a of ['iam:DeleteRolePermissionsBoundary','iam:CreatePolicy','iam:CreatePolicyVersion','iam:DeletePolicy','iam:DeletePolicyVersion','iam:SetDefaultPolicyVersion','iam:AttachRolePolicy','iam:DetachRolePolicy','iam:CreateUser','iam:CreateAccessKey','iam:CreateServiceLinkedRole','access-analyzer:DeleteAnalyzer'])check('execution-explicit-denies','CloudFormationExecutionRole',a,roleArn('Worker'),region,false,[false,false]);
  for(const [action,target] of [['sns:DeleteTopic',arn('sns','MarathonPhotoDev-SecurityAlerts')],['events:PutRule',arn('events','rule/marathon-photo-dev-external-access')]])check('protected-security-alerts','CloudFormationExecutionRole',action!,target!,region,false,[false,true]);
  for(const r of ['LookupRole','ImagePublishingRole'])check('disabled-bootstrap-roles',r,'s3:GetObject','arn:aws:s3:::anything',region,false,[false,false]);
  // An independent contract expectation covers every service action; ancillary bootstrap paths below close the remaining accepted actions.
  own('packaged-assets',['s3:GetObject','s3:GetObjectVersion'],['arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1/SYNTHETIC_ASSET']);
  own('bootstrap-version',['ssm:GetParameters'],[arn('ssm','parameter/cdk-bootstrap/hnb659fds/version')]);
  for(const a of ['ssm:GetParameter','ssm:GetParameters'])check('deployment-version-read','DeploymentActionRole',a,arn('ssm','parameter/cdk-bootstrap/hnb659fds/version'),{},true,[true,true]);
  for(const a of ['s3:GetBucketLocation','s3:ListBucket'])check('deployment-assets-bucket','DeploymentActionRole',a,'arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1',{},true,[true,true]);
  for(const a of ['s3:GetObject','s3:GetObjectVersion'])check('deployment-asset-read','DeploymentActionRole',a,'arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1/SYNTHETIC_ASSET',{},true,[true,true]);
  for(const a of ['s3:GetObject','s3:GetObjectVersion','s3:PutObject','s3:AbortMultipartUpload','s3:ListMultipartUploadParts'])check('file-publisher', 'FilePublishingRole',a,'arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1/SYNTHETIC_ASSET',{},true,[true,true]);
  for(const a of ['s3:GetBucketLocation','s3:ListBucket','s3:ListBucketMultipartUploads'])check('file-publisher-bucket','FilePublishingRole',a,'arn:aws:s3:::cdk-hnb659fds-assets-000000000000-us-east-1',{},true,[true,true]);
  for(const role of ['DeploymentActionRole','FilePublishingRole'])check('asset-wrong-account',role,'s3:GetObject','arn:aws:s3:::cdk-hnb659fds-assets-111111111111-us-east-1/SYNTHETIC_ASSET',{},false,[false,false]);
  for(const a of ['rekognition:DetectText','rekognition:SearchFaces'])check('runtime-biometric-scope','Worker',a,'*',region,a==='rekognition:DetectText',[a==='rekognition:DetectText',a==='rekognition:DetectText']);
  // P4-008: Worker face collection lifecycle only on marathon-* collections in us-east-1 (both layers);
  // other collections, other regions and SearchFaces stay denied; DemoApi gains nothing outside runtime integration.
  const faceCollection=arn('rekognition','collection/marathon-00000000000000000000000000000001-00000000000000000000000000000002');
  for(const a of ['rekognition:CreateCollection','rekognition:IndexFaces','rekognition:DeleteFaces','rekognition:DeleteCollection']){
    check('p4008-worker-face-collection','Worker',a,faceCollection,region,true,[true,true]);
    check('p4008-worker-other-collection','Worker',a,arn('rekognition','collection/other-collection'),region,false,[false,false]);
    check('p4008-worker-wrong-region','Worker',a,arn('rekognition','collection/marathon-x','us-west-2'),{'aws:RequestedRegion':'us-west-2'},false,[false,false]);
  }
  check('p4008-worker-no-search','Worker','rekognition:SearchFaces',faceCollection,region,false,[false,true]);
  for(const a of ['rekognition:IndexFaces','rekognition:SearchFaces','rekognition:DeleteFaces'])check('p4008-demoapi-not-integrated','DemoApi',a,faceCollection,region,false,[false,true]);
  // P4-012: Worker person detection (DetectLabels) in us-east-1 only, both layers; DemoApi and Upload gain nothing.
  check('p4012-worker-person-labels','Worker','rekognition:DetectLabels','*',region,true,[true,true]);
  check('p4012-worker-person-labels-wrong-region','Worker','rekognition:DetectLabels','*',{'aws:RequestedRegion':'us-west-2'},false,[false,false]);
  for(const role of ['DemoApi','Upload'])check('p4012-no-person-labels',role,'rekognition:DetectLabels','*',region,false,[false,true]);
  for(const a of ['logs:CreateLogStream','logs:PutLogEvents'])check('runtime-log-stream','Worker',a,logs+':log-stream:synthetic',region,true,[true,true]);
  const quotas:Doc={documented_source:'https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_iam-quotas.html',documented_managed_characters:6144,documented_inline_role_characters:10240,documented_managed_attachments_default:20,documented_managed_attachments_maximum:25,account_specific_quotas:'NOT_QUERIED_OFFLINE',policies:{},attachments:{},runtime_inline:{}};
  const prior=json('docs/exec-plans/p3-002-ms03-proposal-v2/policy-sizes.json');
  // P3-021: RuntimeBoundary grows by exactly its VariantDeletes statement and one separator.
  const p3021=(n:string,p:Doc):number=>{if(n!=='RuntimeBoundary')return 0;const s=p.Statement.find((x:Doc)=>x.Sid==='VariantDeletes');assert.ok(s);return JSON.stringify(s).replace(/\s/g,'').length+1;};
  for(const [n,p] of Object.entries(policies)){const size=JSON.stringify(p).replace(/\s/g,'').length;assert.equal(size,prior.policies[n].resolved_characters+p3021(n,p as Doc)+(n==='RuntimeBoundary'?p4008BoundaryCharacters(p as Doc)+p4012BoundaryCharacters(p as Doc):0),n);assert.ok(size<=6144);quotas.policies[n]={resolved_characters:size,remaining:6144-size,resolved_document_sha256:hash(p)};}
  for(const [n,r] of Object.entries(bootstrap.Resources) as [string,Doc][])if(r.Type==='AWS::IAM::Role'){const size=r.Properties.ManagedPolicyArns.length;assert.equal(size,prior.existing_attachment_counts[n]);quotas.attachments[n]={identity_managed_policies:size,default_headroom:20-size,boundaries:1,boundary_is_not_an_identity_attachment:true,trust_characters:JSON.stringify(resolveValue(r.Properties.AssumeRolePolicyDocument)).replace(/\s/g,'').length};}
  for(const role of ['Worker','DemoApi','Upload']){const size=JSON.stringify({Version:'2012-10-17',Statement:roles[role].identity}).replace(/\s/g,'').length;assert.ok(size<=10240);quotas.runtime_inline[role]={aggregate_characters:size,remaining:10240-size,identity_managed_attachments:0,boundaries:1};}
  const trust:Doc[]=[];
  function trustCase(id:string,doc:Doc,who:string,context:Doc,expected:boolean):void{const actual=decision(resolveValue(doc).Statement,'sts:AssumeRole','*',context,who);assert.equal(actual.allowed,expected,id);trust.push({id,principal:who,context,expected:expected?'ALLOW':'DENY',actual,discrepancy:false});}
  for(const id of ['DeploymentActionRole','FilePublishingRole']){const doc=bootstrap.Resources[id].Properties.AssumeRolePolicyDocument;const operator=arn('iam','role/SyntheticOperator','');for(const who of [operator,roleArn('Worker'),operator.replace(account,'111111111111')])for(const claimed of [who,operator+'-other',undefined])for(const external of [undefined,'synthetic-external']){const good=who===operator&&claimed===operator&&external===undefined;trustCase(id,doc,who,{...(claimed?{'aws:PrincipalArn':claimed}:{}),...(external?{'sts:ExternalId':external}:{})},good);}}
  for(const [id,r] of Object.entries(union) as [string,Doc][])if(r.Type==='AWS::IAM::Role'){const doc=r.Properties.AssumeRolePolicyDocument;const role=r.Properties.RoleName.replace('MarathonPhotoDev-','');if(role==='Worker'){for(const who of ['lambda.amazonaws.com','ecs-tasks.amazonaws.com','events.amazonaws.com'])trustCase(id,doc,who,{},who==='lambda.amazonaws.com');}
    if(role==='Upload')for(const who of [roleArn('DemoApi'),roleArn('Worker'),roleArn('DemoApi').replace(account,'111111111111')])trustCase(id,doc,who,{},who===roleArn('DemoApi'));
    if(role==='DemoApi')for(const who of ['ecs-tasks.amazonaws.com','lambda.amazonaws.com'])for(const a of [account,'111111111111',undefined])for(const source of [arn('ecs','task/synthetic'),arn('ecs','task/synthetic').replace(account,'111111111111'),undefined]){const good=who==='ecs-tasks.amazonaws.com'&&a===account&&source===arn('ecs','task/synthetic');trustCase(id,doc,who,{...(a?{'aws:SourceAccount':a}:{}),...(source?{'aws:SourceArn':source}:{})},good);}}
  for(const id of ['LookupRole','ImagePublishingRole'])trustCase(id,bootstrap.Resources[id].Properties.AssumeRolePolicyDocument,arn('iam','role/SyntheticOperator',''),{},false);
  const C1:Doc[]=[];
  for(const partition of ['aws','aws-cn'])for(const a of [account,'111111111111']){
    const f=resolver(T,{partition,account:a,region:'us-east-1'});const policy=f(T.Messaging.Resources.ProcessingDeadLetterPolicy1EE9E753.Properties.PolicyDocument.Statement),baseline=json('infra/test/fixtures/ms04-baseline.json');const original=f(baseline.Resources.ProcessingDeadLetterPolicy1EE9E753.Properties.PolicyDocument.Statement);
    const source=`arn:${partition}:events:us-east-1:${a}:rule/${T.Processing.Resources.UploadCleanupSchedule66CEE25C.Properties.Name}`,target=`arn:${partition}:sqs:us-east-1:${a}:MarathonPhotoDev-ProcessingDeadLetter-v1`;
    const sources=[source,source.replace(a,'222222222222'),source.replace('us-east-1','us-west-2'),source+'-other',source.replace('rule/','rule/other-bus/'),source.replace('rule/','rule/default/'),source+'/*','*',undefined,source.replace('arn:'+partition+':',partition==='aws'?'arn:aws-cn:':'arn:aws:')];
    assert.equal(policy.find((s:Doc)=>s.Effect==='Allow').Condition.ArnEquals['aws:SourceArn'],source);assert.equal(policy.find((s:Doc)=>s.Sid==='DenyDirectDeadLetterSend').Condition.ArnNotEquals['aws:SourceArn'],source);
    for(const [index,s] of sources.entries())for(const who of ['events.amazonaws.com','lambda.amazonaws.com','synthetic-runtime-role'])for(const tls of [true,false])for(const action of ['sqs:SendMessage','sqs:ReceiveMessage'])for(const resource of [target,target+'-other']){
      const context={'aws:SecureTransport':String(tls),...(s?{'aws:SourceArn':s}:{})},actual=decision(policy,action,resource,context,who).allowed,expected=index===0&&who==='events.amazonaws.com'&&tls&&action==='sqs:SendMessage'&&resource===target;
      assert.equal(actual,expected);assert.equal(actual,decision(original,action,resource,context,who).allowed);C1.push({partition,account:a,source_case:index,principal:who,tls,action,target_case:resource===target?'exact':'other',expected,actual});
    }
  }assert.equal(C1.length,960);
  const actionCoverage=Object.fromEntries(Object.entries(roles).map(([n,r]:[string,any])=>[n,{identity_actions:[...new Set(r.identity.flatMap((s:Doc)=>arr(s.Action)))].sort(),exercised_actions:[...new Set(cases.filter(c=>c.role===n).map(c=>c.action))].sort()}]));
  for(const [n,r] of Object.entries(roles) as [string,Doc][])for(const a of new Set<string>(r.identity.filter((s:Doc)=>s.Effect==='Allow').flatMap((s:Doc)=>arr(s.Action))))assert.ok(cases.some(c=>c.role===n&&c.action.toLowerCase()===a.toLowerCase()),'unexercised actual identity action '+n+':'+a);
  const groups=Object.fromEntries([...new Set<string>(cases.map(c=>c.group))].sort().map(n=>[n,{cases:cases.filter(c=>c.group===n).length,positive:cases.filter(c=>c.group===n&&c.actual_effective==='ALLOW').length,negative:cases.filter(c=>c.group===n&&c.actual_effective==='DENY').length}]));
  const actualFinal=cases.filter(c=>c.layer_provenance.kind==='ACTUAL_FINAL_ATTACHED_IDENTITY_AND_BOUNDARY');
  return {matrix:{groups,actual_final_layer_case_count:actualFinal.length,actual_final_layer_positive:actualFinal.filter(c=>c.actual_effective==='ALLOW').length,actual_final_layer_negative:actualFinal.filter(c=>c.actual_effective==='DENY').length,controlled_tagging_ablation_case_count:cases.length-actualFinal.length,fixture:{partition:'aws',account,region:'us-east-1',secret_suffix:'Ab12Cd',mapping_identity:'synthetic UUID only'},policy_documents:policies,runtime_identities:Object.fromEntries(['Worker','DemoApi','Upload'].map(n=>[n,roles[n].identity])),template_sha256:Object.fromEntries(Object.entries(T).map(([n,t])=>[n,hash(t)])),case_count:cases.length,positive:cases.filter(c=>c.actual_effective==='ALLOW').length,negative:cases.filter(c=>c.actual_effective==='DENY').length,cases_with_explicit_both_layer_expectations:cases.filter(c=>c.expected_identity==='ALLOW'||c.expected_identity==='DENY').length,historical1029_reexecuted:1029,accepted987_tagging_reexecuted:987,discrepancies:[],action_coverage:actionCoverage,cases,trust_case_count:trust.length,trust_cases:trust,limits:['Finite local IAM model, not AWS IAM simulation, multi-resource API feasibility, SCP/session/resource-policy/live provider proof or MS07 client enforcement.','Historical vectors supply combined expected decisions only; both actual layer decisions recorded. New contract cases separately assert both layers where noted.','Execution S3 prefixes remain broader than exact v1 and lack an account condition; approved historical capability retained, shared-role disposition remains outstanding.','WorkerMappingTagging covers same-account region mapping UUIDs, not exact worker; deliberately not narrowed or misrepresented.','Provider snapshot IDs and F2 lifecycle applicability/context UNKNOWN; no speculative snapshot scopes.','Synthetic account/partition fixtures are not target approval.','Named stack capabilities do not imply client readiness; unsupported client paths and saved-role/custody/IR02/IR03 gates remain separately blocked.']},quotas,C1:{case_count:960,positive:C1.filter(c=>c.actual).length,negative:C1.filter(c=>!c.actual).length,discrepancies:[],cases:C1,limits:'Finite actual-policy comparison, not live provider behavior.'}};
}
