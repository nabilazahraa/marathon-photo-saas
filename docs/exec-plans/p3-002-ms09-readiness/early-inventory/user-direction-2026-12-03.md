# MS09 early-inventory policy direction

Current-user direction,3 December2026; recorded additively against canonical base `eaf5d4e94f352f3d8e2c0c95fdc0d0ea23333411`.

> Permit separately authorized, strictly read-only AWS inventory before full G0 deployment clearance.
> Early inventory requires an independently reviewed command allowlist, confirmed owner authority, exact account and principal binding, approved region, committed-head binding and private evidence handling.
> Early inventory supplies evidence for G0 and G1 but does not complete either gate.
> All existing prerequisites for resource mutations, deployment, bootstrap, recovery, IAM changes, retention decisions and runtime activation remain unchanged.
> Missing permissions, incomplete observations or identity mismatches must stop the affected inspection. No permission expansion or mutation is authorized.

This confirms the distinction in the independently reviewed [clarification](clarification.md) and [closed allowlist](read-only-allowlist.json), and explicitly records that early inspection completes neither G0 nor G1. The frozen v2 candidate, independent reports and historical manifests retain their original bytes and scope.

The statement is policy permission for a separately authorized inspection, not the account/principal-specific inspection record or confirmation of the speaker's applicable owner authority. Publication/committed-head release requirements, confirmed owner authority, private exact account/principal binding and inspection evidence handling remain to be established before AWS inspection. The existing intended profile/region remain `marathon-dev`/`us-east-1`.

No AWS call, authentication, Git publication, task patch application or deployment release patch application occurred while recording this direction.
