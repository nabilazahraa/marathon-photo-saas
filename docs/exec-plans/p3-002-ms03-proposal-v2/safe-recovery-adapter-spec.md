# IR-02: safe recovery adapter specification for MS-07

Status: specified, not implemented. IR-02 remains operationally OPEN until implementation, independent review and request-level verification. This document authorizes no AWS call. It is an additive dependency of MS-07 and MS-09; historical task specifications remain untouched.

## Mandatory request and custody contract

Before planning a mutation, the future adapter must verify an explicitly approved account and us-east-1 endpoint, the exact seven-stack name allowlist and full existing StackId, expected status, reviewed template digest and associated service role. A name alone is insufficient for recovery: a same-name stack recreated with a different ID must stop. Missing, stale or denied readback is not proof of absence or safety. Acquire an exclusive custody lock preventing competing operators, record the precondition generation, and re-read immediately before submission. A lock with no independently established enforcement is insufficient.

The explicit API field is RoleARN; the IAM condition key is cloudformation:RoleArn. Both must select the exact restricted `cdk-hnb659fds-cfn-exec-role-${AWS::AccountId}-us-east-1` role. Do not omit it to reuse a possibly different association. Obtain a resource-level recovery plan for the failed owner, including current managed and retained/detached resources, imports/dependents, retention/replacement policies, snapshot/backup custody, queues, notifications and successful producer stacks. A stack resource listing cannot prove all detached-resource custody. Missing independently authorized inventory is a STOP, not a reason to add discovery permissions.

Every mutating recovery operation requires explicit operation/stack/template/request authorization from the applicable authority, separate from a general permission to troubleshoot. The authorization must identify affected resource identities, possible deletions/replacements and the approved terminal outcome. Retention/deletion and AWS gates apply separately. Preserve RDS deletion protection, required final snapshots and retained secrets/backups; unresolved snapshot/F2 gates block affected recovery. Never infer that successful IAM evaluation supplies these approvals.

Allowed request shapes for the initial adapter, after all prerequisites:

```text
RollbackStack:
  StackName = exact previously verified full StackId
  RoleARN = exact restricted role
  RetainExceptOnCreate = false, explicitly present
  ClientRequestToken = private operation-bound idempotency reference

ContinueUpdateRollback:
  StackName = exact previously verified full StackId
  RoleARN = exact restricted role
  ClientRequestToken = private operation-bound idempotency reference
  ResourcesToSkip, ForceRollback, RetainExceptOnCreate = omitted
```

Use a unique token per approved logical operation; reuse that same token only for retries of the identical request. Never regenerate tokens merely after timeout. Reconcile an uncertain outcome before considering another request. Store tokens and exact request/provenance privately under approved custody, not in source, public logs or repository evidence. Public audit references contain redacted evidence IDs and digests only. Reject unsupported fields, force/orphan flags, SDK defaults and arbitrary request forwarding.

## Status dispatch: API support versus adapter authorization

AWS documents RollbackStack from CREATE_FAILED or UPDATE_FAILED and warns that no prior stable state can result in stack deletion. False RetainExceptOnCreate only avoids the specific Retain override; it does not prevent ordinary Delete-policy cleanup. [RollbackStack API](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_RollbackStack.html).

ContinueUpdateRollback is for UPDATE_ROLLBACK_FAILED; skipped resources can become inconsistent. The initial adapter omits skips entirely. [ContinueUpdateRollback API](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_ContinueUpdateRollback.html).

| Observed stack status | Service/API fact | Initial adapter decision |
|---|---|---|
| CREATE_FAILED | RollbackStack is supported; no known stable state may cause deletion | STOP by default. Preserve successful resources; require a separately reviewed destructive/no-stable-state recovery decision. Do not claim false retention makes this safe |
| UPDATE_FAILED | RollbackStack supports returning toward a prior stable state | Plan only with independently established stable baseline, full affected-resource custody and explicit operation authorization; send exact role and false retention override |
| UPDATE_ROLLBACK_FAILED | ContinueUpdateRollback supports resuming update rollback | Plan only after cause remediation and custody/approval; exact role, no skips/force. If skips appear necessary, STOP for a separate decision |
| ROLLBACK_FAILED | Neither of these two APIs is documented for this status | STOP; retain evidence/custody; no automatic DeleteStack or retry-create |
| ROLLBACK_COMPLETE | Service limits the failed-created stack to deletion | STOP; no DeleteStack permission added, no recreate branch |
| DELETE_FAILED | Deletion recovery is separate; not a valid rollback-status branch | STOP; no deletion retry or force-delete |
| REVIEW_IN_PROGRESS | May be a fresh change-set reservation without resources | No recovery mutation. Only the controlled change-set protocol may advance a reservation it just created and can prove; unproven reservations STOP |
| Any in-progress, terminal-success, unknown or changed status | Not an automatic retry signal | Observe boundedly or STOP. Never dispatch a mutation from a broad suffix match |

The failed-create/delete/review status limits are checked against the [AWS status table](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/view-stack-events.html#cfn-console-view-stack-events-status-codes). Retry/update of preserved failures may be separate service capabilities; they are deliberately not automatic paths in this initial adapter.

## Explicit prohibitions and completion

Do not call the pinned CDK rollback wrapper: it sets RetainExceptOnCreate=true. Do not use automatic failed-stack deletion, termination-protection changes, force rollback, resource orphaning, ResourcesToSkip, producer teardown, protection removal or snapshot skipping. No new DeleteStack, UpdateTerminationProtection, SetStackPolicy or recovery grant is proposed. A refusal/AccessDenied cannot trigger credential escalation, fallback clients or a broader permission request inside the adapter.

Poll named status/events with bounded timeouts and the recorded operation identity. Recheck the exact StackId and RoleARN. Record an approved terminal state, ownership of managed and retained resources, unchanged successful producers, preserved protection/retention and disabled processing. For an ordinary successful update rollback expect UPDATE_ROLLBACK_COMPLETE; any other terminal result must match the separately reviewed plan or remain blocked. Do not treat API acceptance, a timeout or disappearance of the stack as success. Obtain separately authorized resource readback through an appropriate operator path; do not assume the deployment role has new service-read privileges. Failure, uncertainty or custody drift freezes all downstream advancement.

## Offline acceptance requirements

Implement request construction against a recording mock client under MS-07, with no credential discovery or network. Replay [workflow-acceptance-cases.json](workflow-acceptance-cases.json). Assert exact API/field casing, false retention value, explicit role, private idempotent request identity, precise status dispatch, no mutation on every failed guard, no forbidden cleanup request and post-readback gating. Inject status/ID/custody/approval drift between each read and submission; test retries with uncertain outcomes and token reuse. Test all seven stacks and foreign/protected/legacy targets. No operational adapter or acceptance execution is delivered by this specification.
