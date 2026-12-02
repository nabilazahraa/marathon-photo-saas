import { check, keys, text, integer, frozen, Obj } from './ms07b-contract';
export const STACKS = ['MarathonPhotoDevNetwork','MarathonPhotoDevDatabase','MarathonPhotoDevStorage',
  'MarathonPhotoDevMessaging','MarathonPhotoDevApplication','MarathonPhotoDevProcessing','MarathonPhotoDevMonitoring'] as const;
export type Stack = typeof STACKS[number];
export interface Target { name: Stack; account: string; partition: 'aws'; region: 'us-east-1'; role: string; generation: number; stackId: string | null }
export function roleFor(account: string): string { return `arn:aws:iam::${account}:role/cdk-hnb659fds-cfn-exec-role-${account}-us-east-1`; }
export function target(value: unknown, approvedAccount: string, fresh: boolean): Target {
  const t = keys(value,['name','account','partition','region','role','generation','stackId']);
  check((STACKS as readonly unknown[]).includes(t.name), 'TARGET_NAME');
  text(approvedAccount,/^[0-9]{12}$/); check(t.account === approvedAccount && t.partition === 'aws' && t.region === 'us-east-1','TARGET_SCOPE');
  check(t.role === roleFor(approvedAccount),'TARGET_ROLE'); integer(t.generation,1);
  if (fresh) check(t.stackId === null,'FRESH_STACK_ID');
  else stackId(t.stackId,t as unknown as Target);
  return frozen(t) as unknown as Target;
}
export function stackId(value: unknown,t: Target): string {
  const id = text(value);
  const prefix = `arn:aws:cloudformation:us-east-1:${t.account}:stack/${t.name}/`;
  check(id.startsWith(prefix) && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(id.slice(prefix.length)), 'STACK_ID');
  return id;
}
export function changeSetId(value: unknown,t: Target): string {
  const id=text(value); const prefix=`arn:aws:cloudformation:us-east-1:${t.account}:changeSet/`;
  check(id.startsWith(prefix) && /^[A-Za-z][A-Za-z0-9-]{0,127}\/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(id.slice(prefix.length)), 'CHANGESET_ID'); return id;
}
export function token(value: unknown): string { return text(value,/^[A-Za-z0-9][-A-Za-z0-9]{0,127}$/); }
export function tags(value: unknown, optional: unknown = []): void {
  check(Array.isArray(value) && Array.isArray(optional),'TAGS');
  const required = { env:'dev', project:'marathon-photo', task:'P3-002' } as const;
  const approved = new Map<string,string>(Object.entries(required));
  for(const pair of optional) { const p=keys(pair,['Key','Value']); const k=text(p.Key,/^[A-Za-z][A-Za-z0-9:_./-]{0,127}$/); check(!approved.has(k) && !k.startsWith('aws:'),'OPTIONAL_TAG'); approved.set(k,text(p.Value)); }
  const seen=new Set<string>();
  for(const pair of value) { const p=keys(pair,['Key','Value']); const k=text(p.Key); check(!seen.has(k),'DUPLICATE_TAG'); seen.add(k); check(approved.get(k)===p.Value,'TAG_VALUE'); }
  check(seen.size===approved.size && [...approved.keys()].every(k=>seen.has(k)), 'TAG_MISSING');
}
export function parameters(value: unknown,t: Target): void {
  check(Array.isArray(value),'PARAMETERS'); const seen=new Set<string>(); const values:Obj=Object.create(null) as Obj;
  for(const pair of value) { const p=keys(pair,['ParameterKey','ParameterValue']);const k=text(p.ParameterKey); check(!seen.has(k),'DUPLICATE_PARAMETER');seen.add(k);values[k]=text(p.ParameterValue,/^[^\x00-\x1f\x7f]{0,4096}$/); }
  const allowed=['ApprovedDevAccount','BootstrapVersion'];
  if(t.name==='MarathonPhotoDevStorage') allowed.push('UploadOrigin');
  if(t.name==='MarathonPhotoDevProcessing') allowed.push('CleanupOrganizationId','CleanupEventId');
  if(t.name==='MarathonPhotoDevMonitoring') allowed.push('ApprovedAlertEmail','AlertDestinationApproval');
  check(Object.keys(values).every(k=>allowed.includes(k)) && values.ApprovedDevAccount===t.account && values.BootstrapVersion==='/cdk-bootstrap/hnb659fds/version','PARAMETER_SCHEMA');
  if(t.name==='MarathonPhotoDevStorage' && values.UploadOrigin!==undefined) text(values.UploadOrigin,/^$|^https:\/\/[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:[0-9]{1,5})?$|^http:\/\/localhost(:[0-9]{1,5})?$/);
  for(const k of ['CleanupOrganizationId','CleanupEventId']) if(values[k]!==undefined) text(values[k],/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/);
  if(t.name==='MarathonPhotoDevMonitoring') { const email=text(values.ApprovedAlertEmail,/^[^\s@]+@[^\s@]+\.[^\s@]+$/); check(email.length>=3 && email.length<=254,'EMAIL_LENGTH'); text(values.AlertDestinationApproval,/.*\S.*/); }
}
