import {fixture,m,test,assert,fs,path,clone} from './ms07b-targets.test';
export function record(id='synthetic-operation'):m.RecordInput{return {operationId:id,targetDigest:'1'.repeat(64),generation:1,requestDigest:'2'.repeat(64),inputDigest:'3'.repeat(64),tokenDigest:m.digest(id),gateDigest:'5'.repeat(64),custodyDigest:'6'.repeat(64),state:'INTENT',detailDigest:'7'.repeat(64)};}
test('MS07B durable append-only journal: restart, verified transitions, unchanged prefixes and token ownership',()=>{
  const f=fixture();const a=f.journal.append(record());const filename=path.join(f.root,'0000000001.json');const original=fs.readFileSync(filename);
  f.journal.append({...record(),state:'ACCEPTED'});f.journal.append({...record(),state:'VERIFIED'});assert.deepEqual(fs.readFileSync(filename),original);
  const reopened=new m.PrivateJournal(f.root,'synthetic-journal',f.key,f.anchorPort);assert.equal(reopened.read().length,3);
  assert.throws(()=>reopened.append(record()),/JOURNAL_TRANSITION/);assert.throws(()=>reopened.append({...record('other-operation'),tokenDigest:record().tokenDigest}),/JOURNAL_TOKEN_OWNERSHIP/);
});
test('MS07B journal rejects missing, corrupt, partial, tampered, reordered, duplicate and rollback-prefix files',()=>{
  for(const mode of ['missing','corrupt','partial','tampered','reordered','duplicate','prefix']){
    const f=fixture();f.journal.append(record());f.journal.append({...record(),state:'ACCEPTED'});const one=path.join(f.root,'0000000001.json'),two=path.join(f.root,'0000000002.json');
    if(mode==='missing')fs.unlinkSync(one);if(mode==='corrupt')fs.writeFileSync(one,'{');if(mode==='partial')fs.writeFileSync(path.join(f.root,'.pending-stale'),'partial');
    if(mode==='tampered'){const v=JSON.parse(fs.readFileSync(one,'utf8'));v.body.generation=2;fs.writeFileSync(one,JSON.stringify(v));}
    if(mode==='reordered'){const a=fs.readFileSync(one);fs.writeFileSync(one,fs.readFileSync(two));fs.writeFileSync(two,a);}
    if(mode==='duplicate')fs.copyFileSync(one,path.join(f.root,'0000000003.json'));if(mode==='prefix')fs.unlinkSync(two);
    assert.throws(()=>new m.PrivateJournal(f.root,'synthetic-journal',f.key,f.anchorPort),Error,mode);
  }
});
test('MS07B journal write/flush/publication injected faults stop dispatch and preserve forensic state',()=>{
  for(const window of ['BEFORE_DURABLE_WRITE','AFTER_WRITE_BEFORE_FLUSH','AFTER_FLUSH_BEFORE_PUBLISH','AFTER_PUBLISH_BEFORE_CLAIM']){
    const f=fixture();f.setFault(window);assert.throws(()=>f.recover());assert.equal(f.mutations().length,0);
    if(window==='BEFORE_DURABLE_WRITE')assert.equal(f.journal.read().length,0);else assert.throws(()=>new m.PrivateJournal(f.root,'synthetic-journal',f.key,f.anchorPort));
  }
});
test('MS07B journal rejects path traversal operation IDs and filesystem junction hazards',()=>{
  const f=fixture();assert.throws(()=>f.journal.append({...record(),operationId:'../escape'}));assert.equal(f.journal.read().length,0);
  const link=f.root+'-junction';fs.symlinkSync(f.root,link,process.platform==='win32'?'junction':'dir');assert.throws(()=>new m.PrivateJournal(link,'synthetic-journal',f.key,f.anchorPort),/JOURNAL_PATH/);
});

test('MS07B private malformed journal bytes and filesystem paths are sanitized in errors',()=>{
  const f=fixture();f.journal.append(record());const marker='PRIVATE_SYNTHETIC_JOURNAL_MARKER';fs.writeFileSync(path.join(f.root,'0000000001.json'),marker);
  assert.throws(()=>f.journal.read(),(e:unknown)=>e instanceof m.Stop&&e.reason==='JOURNAL_JSON'&&!e.message.includes(marker));
  assert.throws(()=>new m.PrivateJournal(path.join(f.root,'private-missing-directory'),'synthetic-journal',f.key,f.anchorPort),(e:unknown)=>e instanceof m.Stop&&e.reason==='JOURNAL_IO_STOP'&&!e.message.includes(f.root));
});
