# IR-04: supported client paths and stop conditions

Status: design contract, not a deployed or implemented client. Applies to the pinned CLI evidence only; a tool/SDK/CLI upgrade requires renewed review. Historical v1 summaries remain unchanged.

The supported initial deployment direction is an explicitly controlled, single top-level stack change-set flow in the exact approved account/us-east-1 environment, using the restricted existing shared execution role. Every step needs the review/custody/approval checks in [controlled-change-set-spec.md](controlled-change-set-spec.md). Recovery is a separate [status-specific protocol](safe-recovery-adapter-spec.md). These are requirements for MS-07 implementation and MS-09 verification, not authorization to run them now.

## Permitted capability versus client workflow

The IAM proposal preserves bounded CreateStack/UpdateStack and rollback capabilities and adds only conditional stack tag dependencies. The initial client must not expose all permitted actions as a generic request proxy. Its mutation allowlist is reviewed CreateChangeSet and exact-ID ExecuteChangeSet; separately authorized recovery uses only its two precise supported request shapes. Optional later direct operations require a separately reviewed workflow. No script may fall back from a denied operation to a different command, credential, role or broader resource scope.

Required tags remain env=dev, project=marathon-photo, task=P3-002 in the assembly, creation request, reviewed change set and final readback. Optional-tag changes may occur only in a specifically approved later update; removal/alteration of a required tag always stops. The tag grant enforces approved parent context and seven-stack scope, not tag-value integrity by itself.

## Named reads and unsupported paths

Named DescribeStacks, DescribeStackEvents, DescribeStackResources, GetTemplate and DescribeChangeSet already fit the reviewed scopes. Seven-stack GetTemplateSummary remains scoped; its TemplateBody/TemplateURL mode is not granted. The four legacy inspection reads remain temporary custody evidence only, never a migration or mutation path. ValidateTemplate remains caller-template validation, not account discovery.

The full review found the pinned body/URL summary call in import/orphan discovery, with another summary path in garbage collection, not the inspected ordinary top-level fresh deployment. Keep global summaries, import/adoption (including automatic import flags), orphan discovery, hotswap, nested stacks, garbage collection, account-wide enumeration and unnecessary inspection unsupported. Do not add ListStacks/ListExports/ListImports/ListStackResources, toolkit inspection, DescribeEvents/DescribeChangeSetHooks or new service APIs for optional paths. [Summary input contract](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_GetTemplateSummary.html), [named DescribeStacks](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_DescribeStacks.html).

Pinned CLI source sends required tags, sets the unsafe rollback retention override, and contains failed-stack/change-set cleanup and termination-protection branches. [Exact excerpts](pinned-cli-evidence.json) identify the contract. The proposed adapter must bypass those broad wrapper branches by constructing only approved requests. Permission denial remains a secondary stop; client preconditions must stop before issuing a forbidden call. This specification does not patch the CLI or implement a live wrapper.

## Mandatory STOP conditions

- Any account/region/partition/StackId mismatch, protected/legacy/lookalike target, unsupported status or unauthenticated absence check.
- Missing explicit RoleARN on an action that accepts it, unproven saved-role request, conflicting association or loss of exclusive custody.
- Missing CreateAction context for the tag dependency, different authorization resource checks or a newly required service action. Standalone tagging remains denied.
- RetainExceptOnCreate=true, automatic failed-stack deletion, protection toggles, force/orphan/skip behavior, successful-provider teardown or final-snapshot skipping.
- Existing unproven change sets, implicit cleanup, no-change auto-delete/retry, unauthorized replacement/deletion/import/nested operations or unreconciled template/parameter/tag/asset digest changes.
- Missing/denied bootstrap SSM version prerequisite, an attempted CDKToolkit/foundation fallback, missing custody/inventory or missing snapshot/F2/shared-role/owner/release decisions.
- New lint diagnostics, changed pinned-client hash/version, unexpected API result, status drift, timeout or uncertain mutation outcome.

A STOP preserves evidence and state and produces a private custody reference plus sanitized reason. It never triggers automatic deletion, permission expansion, cleanup-script execution or another stack's deployment. All 75 resources, alarms, disabled processing, P3-023/P3-024 controls and AGENTS invariants remain mandatory.
