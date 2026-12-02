import { createHmac, timingSafeEqual } from 'node:crypto';
import { check, keys, text, integer, canonical, frozen, digest, bytesDigest, Obj, same, object, parseJson } from './ms07b-contract';
export interface TrustKey { issuer: string; purpose: string; key: Uint8Array }
/* Keys and revocation state arrive through private authority configuration, never a request. */
export class EvidenceVerifier {
  private readonly keys: readonly TrustKey[];
  constructor(keys: readonly TrustKey[], private readonly now:()=>number, private readonly revoked:(id:string)=>boolean) {
    check(keys.length>0 && keys.every(k=>k.key.byteLength>=32),'TRUST_KEYS');
    check(new Set(keys.map(k=>k.issuer+'\0'+k.purpose)).size===keys.length,'TRUST_DUPLICATE');
    this.keys=keys.map(k=>({...k,key:Uint8Array.from(k.key)}));
  }
  verify(value: unknown,purpose: string,context: string): Obj {
    const e=keys(value,['version','issuer','purpose','context','issuedAt','expiresAt','id','body','signature']);
    check(e.version===1 && e.purpose===purpose && e.context===context,'EVIDENCE_CONTEXT');
    text(e.issuer);text(e.id);text(e.signature,/^[a-f0-9]{64}$/);integer(e.issuedAt);integer(e.expiresAt);
    const now=this.now();check(Number.isSafeInteger(now) && (e.issuedAt as number)<=now && now<(e.expiresAt as number) && !this.revoked(e.id as string),'EVIDENCE_CURRENT');
    const key=this.keys.find(k=>k.issuer===e.issuer && k.purpose===purpose);check(key,'EVIDENCE_ISSUER');
    const {signature,...unsigned}=e; const expected=createHmac('sha256',key.key).update(canonical(unsigned)).digest();
    check(timingSafeEqual(expected,Buffer.from(signature as string,'hex')),'EVIDENCE_SIGNATURE');
    return frozen(object(e.body));
  }
}
export interface Content { template: string; assets: { reference:string; version:string; bytes:string }[]; parameters: unknown; tags: unknown; templateURL:string }
export function contentIdentity(value: unknown): Obj {
  const c=keys(value,['template','assets','parameters','tags','templateURL']);text(c.template,/^[\s\S]{1,1048576}$/);
  const template=parseJson(c.template as string,'TEMPLATE_JSON');const t=keys(template,['Resources'],['Parameters','Outputs','Conditions','Mappings','Description','AWSTemplateFormatVersion','Metadata','Rules']);
  const inspect=(v:unknown,depth=0):void=>{check(depth<=64,'TEMPLATE_DEPTH');if(Array.isArray(v))v.forEach(x=>inspect(x,depth+1));else if(v&&typeof v==='object'){const o=object(v);check(!Object.hasOwn(o,'Fn::Transform')&&!Object.hasOwn(o,'Transform'),'MACRO_TEMPLATE');Object.values(o).forEach(x=>inspect(x,depth+1));}};inspect(t);
  const resources=keys(t.Resources,[],Object.keys(t.Resources as object));
  for(const r of Object.values(resources)) { const x=keys(r,['Type'],['Properties','DeletionPolicy','UpdateReplacePolicy','DependsOn','Metadata','Condition','CreationPolicy','UpdatePolicy']);check(x.Type!=='AWS::CloudFormation::Macro','MACRO_TEMPLATE');check(x.Type!=='AWS::CloudFormation::Stack' && typeof x.Type==='string','NESTED_TEMPLATE'); }
  check(Array.isArray(c.assets),'ASSETS'); const seen=new Set<string>();
  const assets=c.assets.map(a=>{const x=keys(a,['reference','version','bytes']);const reference=text(x.reference);text(x.version);text(x.bytes,/^[\s\S]*$/);check(!seen.has(reference),'ASSET_DUPLICATE');seen.add(reference);return {reference,version:x.version,sha256:bytesDigest(x.bytes as string)};});
  text(c.templateURL,/^https:\/\/[^\s?#]+$/);
  return frozen({raw:bytesDigest(c.template as string),canonical:digest(template),parameters:digest(c.parameters),tags:digest(c.tags),assets:digest(assets),templateURL:c.templateURL!});
}
export function verifyContent(value: unknown,approved: unknown): void { same(contentIdentity(value),approved,'CONTENT_IDENTITY'); }
