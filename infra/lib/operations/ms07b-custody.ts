import { check, digest, frozen, same, Obj, Mutation } from './ms07b-contract';
import { Target } from './ms07b-target';
import { EvidenceVerifier } from './ms07b-provenance';
export interface ClaimInput { target:Target; operationId:string; operation:Mutation; requestDigest:string; intentDigest:string; authorizationDigest:string }
export interface CustodyAuthority {
  current(target:Target):unknown;
  compareAndClaim(input:ClaimInput,currentEvidence:unknown):unknown;
  consume(claim:unknown,input:ClaimInput):boolean;
}
/* Local locks are deliberately absent from the custody-authority port. */
export class Custody {
  constructor(private readonly authority:CustodyAuthority,private readonly trust:EvidenceVerifier) {}
  current(target:Target):unknown {
    const evidence=this.authority.current(target);const b=this.trust.verify(evidence,'custody',digest(target));
    same(b,{generation:target.generation,exclusive:true},'CUSTODY_GENERATION');return frozen(evidence);
  }
  claim(input:ClaimInput):unknown {
    const current=this.current(input.target);const claim=this.authority.compareAndClaim(frozen(input),current);
    const b=this.trust.verify(claim,'dispatch-claim',digest(input));same(b,{generation:input.target.generation,claimed:true},'CUSTODY_CLAIM');return frozen(claim);
  }
  consume(claim:unknown,input:ClaimInput,revalidate:()=>void):void {
    this.current(input.target);this.trust.verify(claim,'dispatch-claim',digest(input));revalidate();
    check(this.authority.consume(claim,frozen(input))===true,'CUSTODY_ATOMIC_CONSUME');
  }
}
