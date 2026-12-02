/* Credential-free MS-07B contract. No service client or command entry point. */
import { createHash } from 'node:crypto';
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type Obj = { [key: string]: Json };
export class Stop extends Error { constructor(readonly reason: string) { super(reason); } }
export function check(ok: unknown, reason: string): asserts ok { if (!ok) throw new Stop(reason); }
export function object(value: unknown): Obj {
  check(value !== null && typeof value === 'object' && !Array.isArray(value) &&
    (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null), 'OBJECT');
  const descriptors = Object.getOwnPropertyDescriptors(value);
  check(Reflect.ownKeys(value).length === Object.keys(value).length &&
    Object.values(descriptors).every(d => d.enumerable && 'value' in d), 'PLAIN_DATA');
  return value as Obj;
}
export function keys(v: unknown, required: readonly string[], optional: readonly string[] = []): Obj {
  const o = object(v);
  check(required.every(k => Object.hasOwn(o, k)) && Object.keys(o).every(k => [...required, ...optional].includes(k)), 'FIELDS');
  return o;
}
export function text(v: unknown, pattern = /^[^\x00-\x1f\x7f]{1,2048}$/): string {
  check(typeof v==='string','STRING');const match=pattern.exec(v);check(match && match.index===0 && match[0].length===v.length,'STRING');return v;
}
export function integer(v: unknown, minimum = 0): number { check(Number.isSafeInteger(v) && (v as number) >= minimum, 'INTEGER'); return v as number; }
export function canonical(v: unknown): string {
  if (v === null || typeof v === 'string' || typeof v === 'boolean') return JSON.stringify(v);
  if (typeof v === 'number') { check(Number.isFinite(v), 'NUMBER'); return JSON.stringify(v); }
  if (Array.isArray(v)) { check(Object.keys(v).length === v.length, 'DENSE_ARRAY'); return '[' + v.map(canonical).join(',') + ']'; }
  const o = object(v); return '{' + Object.keys(o).sort().map(k => JSON.stringify(k) + ':' + canonical(o[k])).join(',') + '}';
}
export function digest(v: unknown): string { return createHash('sha256').update(canonical(v)).digest('hex'); }
export function bytesDigest(v: string | Uint8Array): string { return createHash('sha256').update(v).digest('hex'); }
export function same(a: unknown, b: unknown, reason: string): void { check(canonical(a) === canonical(b), reason); }
export function frozen<T>(v: T): T {
  const copy = JSON.parse(canonical(v)) as T;
  const freeze = (x: unknown): void => { if (x && typeof x === 'object') { Object.values(x).forEach(freeze); Object.freeze(x); } };
  freeze(copy); return copy;
}
export function parseJson(value:string,reason:string):unknown {try{return JSON.parse(value) as unknown;}catch{throw new Stop(reason);}}
export const MUTATIONS = ['CreateChangeSet','ExecuteChangeSet','RollbackStack','ContinueUpdateRollback'] as const;
export type Mutation = typeof MUTATIONS[number];
export const READS = ['DescribeStacks','DescribeStackEvents','DescribeStackResources','GetTemplate','DescribeChangeSet'] as const;
export type Read = typeof READS[number];
export const STATUSES = [
  'CREATE_IN_PROGRESS','CREATE_FAILED','CREATE_COMPLETE','ROLLBACK_IN_PROGRESS','ROLLBACK_FAILED','ROLLBACK_COMPLETE',
  'DELETE_IN_PROGRESS','DELETE_FAILED','DELETE_COMPLETE','UPDATE_IN_PROGRESS','UPDATE_COMPLETE_CLEANUP_IN_PROGRESS',
  'UPDATE_COMPLETE','UPDATE_FAILED','UPDATE_ROLLBACK_IN_PROGRESS','UPDATE_ROLLBACK_FAILED',
  'UPDATE_ROLLBACK_COMPLETE_CLEANUP_IN_PROGRESS','UPDATE_ROLLBACK_COMPLETE','REVIEW_IN_PROGRESS',
  'IMPORT_IN_PROGRESS','IMPORT_COMPLETE','IMPORT_ROLLBACK_IN_PROGRESS','IMPORT_ROLLBACK_FAILED','IMPORT_ROLLBACK_COMPLETE',
] as const;
export function statusDecision(status: unknown): 'RollbackStack'|'ContinueUpdateRollback'|'OBSERVE'|'STOP' {
  if (status === 'UPDATE_FAILED') return 'RollbackStack';
  if (status === 'UPDATE_ROLLBACK_FAILED') return 'ContinueUpdateRollback';
  if (typeof status !== 'string' || !(STATUSES as readonly string[]).includes(status) ||
    ['CREATE_FAILED','ROLLBACK_FAILED','ROLLBACK_COMPLETE','DELETE_FAILED','DELETE_COMPLETE','REVIEW_IN_PROGRESS','IMPORT_ROLLBACK_FAILED'].includes(status)) return 'STOP';
  return 'OBSERVE';
}
export type Fault = (window: string) => void;
export const noFault: Fault = () => {};
