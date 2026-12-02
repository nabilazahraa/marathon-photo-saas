import * as fs from 'node:fs';
import * as path from 'node:path';
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { check, keys, text, integer, canonical, digest, frozen, same, Obj, Fault, noFault, Stop, parseJson } from './ms07b-contract';
export interface Anchor { sequence:number; digest:string }
/* Must be an independently durable monotonic authority. No local-backend default. */
export interface JournalAnchor { read():Anchor; compareAndAppend(prior:Anchor,next:Anchor):boolean }
export type JournalState='INTENT'|'ACCEPTED'|'REJECTED_BEFORE_SEND'|'UNCERTAIN'|'VERIFIED'|'FROZEN'|'REDELIVERY';
export interface JournalRecord {
  version:1; sequence:number; previous:string; issuer:string; operationId:string; targetDigest:string;
  generation:number; requestDigest:string; inputDigest:string; tokenDigest:string;
  gateDigest:string; custodyDigest:string; state:JournalState; detailDigest:string; evidence:Obj;
}
export type RecordInput=Omit<JournalRecord,'version'|'sequence'|'previous'|'issuer'|'evidence'> & { evidence?:Obj };
const states=['INTENT','ACCEPTED','REJECTED_BEFORE_SEND','UNCERTAIN','VERIFIED','FROZEN','REDELIVERY'];
const recordKeys=['version','sequence','previous','issuer','operationId','targetDigest','generation','requestDigest',
  'inputDigest','tokenDigest','gateDigest','custodyDigest','state','detailDigest','evidence'];
function safeDirectory(dir:string):string {
  const absolute=path.resolve(dir);let current=path.parse(absolute).root;
  for(const part of absolute.slice(current.length).split(path.sep).filter(Boolean)) {
    current=path.join(current,part);const st=fs.lstatSync(current);check(st.isDirectory() && !st.isSymbolicLink(),'JOURNAL_PATH');
  }
  check(fs.realpathSync.native(absolute).toLowerCase()===absolute.toLowerCase(),'JOURNAL_REALPATH');return absolute;
}
export class PrivateJournal {
  private readonly root:string;private readonly secret:Uint8Array;
  constructor(directory:string,private readonly issuer:string,key:Uint8Array,private readonly anchor:JournalAnchor,private readonly fault:Fault=noFault) {
    try{this.root=safeDirectory(directory);}catch(e){if(e instanceof Stop)throw e;throw new Stop('JOURNAL_IO_STOP');}text(issuer,/^[A-Za-z0-9-]{1,80}$/);check(key.length>=32,'JOURNAL_KEY');this.secret=Uint8Array.from(key);this.read();
  }
  private mac(body:unknown):Buffer {return createHmac('sha256',this.secret).update(canonical(body)).digest();}
  read():readonly JournalRecord[] {try{return this.readPrivate();}catch(e){if(e instanceof Stop)throw e;throw new Stop('JOURNAL_IO_STOP');}}
  private readPrivate():readonly JournalRecord[] {
    safeDirectory(this.root);const names=fs.readdirSync(this.root).sort();
    check(names.every(n=>/^[0-9]{10}\.json$/.test(n)),'JOURNAL_PARTIAL_OR_WRITER');
    const records:JournalRecord[]=[];let previous='0'.repeat(64);let sequence=0;
    const identities=new Map<string,unknown>();const tokens=new Map<string,string>();const latest=new Map<string,string>();
    for(const n of names) {
      const filename=path.join(this.root,n);const st=fs.lstatSync(filename);check(st.isFile() && !st.isSymbolicLink() && st.nlink===1,'JOURNAL_FILE');
      const raw=fs.readFileSync(filename,'utf8');const wrapper=keys(parseJson(raw,'JOURNAL_JSON'),['body','signature']);
      const b=keys(wrapper.body,recordKeys);text(wrapper.signature,/^[a-f0-9]{64}$/);
      check(timingSafeEqual(this.mac(b),Buffer.from(wrapper.signature as string,'hex')),'JOURNAL_SIGNATURE');
      check(raw===canonical(wrapper)+'\n','JOURNAL_ENCODING');
      check(b.version===1 && b.issuer===this.issuer && b.sequence===++sequence && b.previous===previous && n===String(sequence).padStart(10,'0')+'.json','JOURNAL_CHAIN');
      text(b.operationId,/^[A-Za-z0-9-]{1,128}$/);integer(b.generation,1);
      for(const k of ['targetDigest','requestDigest','inputDigest','tokenDigest','gateDigest','custodyDigest','detailDigest'])text(b[k],/^[a-f0-9]{64}$/);
      check(states.includes(b.state as string),'JOURNAL_STATE');keys(b.evidence,[],Object.keys(b.evidence as object));
      const identity={targetDigest:b.targetDigest,generation:b.generation,requestDigest:b.requestDigest,inputDigest:b.inputDigest,tokenDigest:b.tokenDigest};
      const id=b.operationId as string;const old=identities.get(id);
      if(old) {same(identity,old,'JOURNAL_IDENTITY');const prior=latest.get(id);
        const permitted:Record<string,readonly string[]>={INTENT:['ACCEPTED','REJECTED_BEFORE_SEND','UNCERTAIN','FROZEN','REDELIVERY'],REJECTED_BEFORE_SEND:['REDELIVERY','FROZEN'],VERIFIED:['FROZEN'],ACCEPTED:['VERIFIED','FROZEN','UNCERTAIN'],UNCERTAIN:['VERIFIED','REDELIVERY','FROZEN','ACCEPTED'],REDELIVERY:['ACCEPTED','UNCERTAIN','REJECTED_BEFORE_SEND','FROZEN']};
        check(prior && permitted[prior]?.includes(b.state as string),'JOURNAL_TRANSITION');
      } else {check(b.state==='INTENT','JOURNAL_MISSING_INTENT');check(!tokens.has(b.tokenDigest as string),'JOURNAL_TOKEN_OWNERSHIP');identities.set(id,identity);tokens.set(b.tokenDigest as string,id);}
      latest.set(id,b.state as string);records.push(frozen(b) as unknown as JournalRecord);previous=digest(wrapper);
    }
    same(this.anchor.read(),{sequence,digest:previous},'JOURNAL_ANCHOR');return Object.freeze(records);
  }
  append(input:RecordInput):JournalRecord {try{return this.appendPrivate(input);}catch(e){if(e instanceof Stop)throw e;throw new Stop('JOURNAL_IO_STOP');}}
  private appendPrivate(input:RecordInput):JournalRecord {
    this.fault('BEFORE_DURABLE_WRITE');const priorRecords=this.read();const prior=this.anchor.read();
    const record={version:1,sequence:prior.sequence+1,previous:prior.digest,issuer:this.issuer,...frozen(input),evidence:frozen(input.evidence??{})};
    // Validate transitions before publishing by the same checks used on restart, without changing authoritative state.
    const last=priorRecords.filter(r=>r.operationId===input.operationId).at(-1);
    if(!last) {check(input.state==='INTENT','JOURNAL_MISSING_INTENT');check(!priorRecords.some(r=>r.tokenDigest===input.tokenDigest),'JOURNAL_TOKEN_OWNERSHIP');}
    else {
      for(const k of ['targetDigest','generation','requestDigest','inputDigest','tokenDigest'] as const) check(last[k]===input[k],'JOURNAL_IDENTITY');
      const next:Record<string,readonly string[]>={INTENT:['ACCEPTED','REJECTED_BEFORE_SEND','UNCERTAIN','FROZEN','REDELIVERY'],REJECTED_BEFORE_SEND:['REDELIVERY','FROZEN'],VERIFIED:['FROZEN'],ACCEPTED:['VERIFIED','FROZEN','UNCERTAIN'],UNCERTAIN:['VERIFIED','REDELIVERY','FROZEN','ACCEPTED'],REDELIVERY:['ACCEPTED','UNCERTAIN','REJECTED_BEFORE_SEND','FROZEN']};
      check(next[last.state]?.includes(input.state),'JOURNAL_TRANSITION');
    }
    keys(record,recordKeys);text(record.operationId,/^[A-Za-z0-9-]{1,128}$/);integer(record.generation,1);
    for(const k of ['targetDigest','requestDigest','inputDigest','tokenDigest','gateDigest','custodyDigest','detailDigest'] as const) text(record[k],/^[a-f0-9]{64}$/);
    check(states.includes(record.state),'JOURNAL_STATE');
    const lock=path.join(this.root,'.writer');const lockFd=fs.openSync(lock,'wx',0o600);
    // Failures preserve partial files/lock as forensic evidence; never automatically remove a crashed writer's lock.
    let completed=false;
    try {
      same(this.anchor.read(),prior,'JOURNAL_CONCURRENT');
      const body=canonical({body:record,signature:this.mac(record).toString('hex')})+'\n';
      const pending=path.join(this.root,'.pending-'+randomBytes(16).toString('hex'));const fd=fs.openSync(pending,'wx',0o600);
      try {fs.writeFileSync(fd,body,'utf8');this.fault('AFTER_WRITE_BEFORE_FLUSH');fs.fsyncSync(fd);this.fault('AFTER_FLUSH_BEFORE_PUBLISH');} finally {fs.closeSync(fd);}
      const dest=path.join(this.root,String(record.sequence).padStart(10,'0')+'.json');
      // link is no-clobber publication; rename would overwrite on some supported hosts.
      fs.linkSync(pending,dest);fs.unlinkSync(pending);
      if(process.platform!=='win32') {const dir=fs.openSync(this.root,'r');try{fs.fsyncSync(dir);}finally{fs.closeSync(dir);}}
      this.fault('AFTER_PUBLISH_BEFORE_CLAIM');
      check(this.anchor.compareAndAppend(prior,{sequence:record.sequence,digest:digest({body:record,signature:this.mac(record).toString('hex')})}),'JOURNAL_ANCHOR_CAS');
      completed=true;
    } finally {fs.closeSync(lockFd);if(completed)fs.unlinkSync(lock);}
    return frozen(record) as JournalRecord;
  }
  operation(id:string):readonly JournalRecord[] {text(id,/^[A-Za-z0-9-]{1,128}$/);return this.read().filter(r=>r.operationId===id);}
}
