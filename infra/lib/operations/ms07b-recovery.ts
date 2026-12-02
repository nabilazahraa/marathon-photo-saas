import { check, Obj, statusDecision, Stop } from './ms07b-contract';
import {namedTerminalEvidence} from './ms07b-readback';
import { OperationSession } from './ms07b-create';
export class Recovery extends OperationSession {
  recover(status:unknown,request:Obj):Obj {
    const op=statusDecision(status);check(op==='RollbackStack'||op==='ContinueUpdateRollback','RECOVERY_STOP');
    const p=this.plan(op,request);check(p.target.stackId!==null,'RECOVERY_STACK_ID');
    const before=()=>{const b=this.observed('before',p,p.target);check(b.status===status,'STATUS_CHANGED');};before();
    try {
      const result=this.dispatch(op,request,p,before);namedTerminalEvidence(this.deps.transport,this.scope(),'UPDATE_ROLLBACK_COMPLETE',this.deps.content(),p.expected.terminal,this.fault);
      this.fault('POSTCHECK');const terminal=this.observed('terminal',p,p.target);check(terminal.status==='UPDATE_ROLLBACK_COMPLETE','RECOVERY_TERMINAL');
      this.verified(p.id,terminal);return result;
    } catch(e) {if(e instanceof Stop && ['UNCERTAIN','OUTCOME_UNCERTAIN','REJECTED_BEFORE_SEND'].includes(e.reason))throw e;if(this.deps.journal.operation(p.id).length)return this.freeze(p.id,e instanceof Stop?e.reason:'RECOVERY_STOP');this.frozenState=true;throw e;}
  }
}
