# IR-01: v2 stack-tag authorization correction

Status: corrected and locally verified in the unapplied proposal; awaiting focused independent confirmation. The historical full-artifact review remains unchanged and its original NO-GO verdict is not rewritten.

## Exact correction and narrower action scope

V2 adds two statements to the existing DeploymentBoundary document, reusing the identical seven-entry applicationStacks ARN array:

```typescript
allow('ApplicationStackTagging', ['cloudformation:TagResource'], applicationStacks, {
  StringEquals: { 'aws:RequestedRegion': 'us-east-1',
    'cloudformation:CreateAction': ['CreateChangeSet', 'ExecuteChangeSet', 'CreateStack', 'UpdateStack'] },
}),
allow('ApplicationStackUntagging', ['cloudformation:UntagResource'], applicationStacks, {
  StringEquals: { 'aws:RequestedRegion': 'us-east-1',
    'cloudformation:CreateAction': ['CreateChangeSet', 'ExecuteChangeSet', 'UpdateStack'] },
}),
```

The action-specific parent-operation table lists TagResource for CreateStack and both actions for CreateChangeSet, ExecuteChangeSet and UpdateStack. Accordingly v2 excludes the undocumented UntagResource/CreateStack combination. This is a conservative restriction, not evidence that any unchanged-tag call necessarily untags. The generic AWS CreateAction example permits both actions under CreateStack; v2 chooses the narrower operation-table contract and stops if a future client/service path requires more. [AWS authorization contract](https://docs.aws.amazon.com/service-authorization/latest/reference/list_cloudformation.html), [CreateAction example](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/security_iam_id-based-policy-examples.html#security_iam_id-based-policy-examples-createaction).

CreateAction is service-supplied authorization context, not a new client request field. Missing context fails StringEquals. Neither action gets a standalone grant. Tagging supports stack, change-set and stack-set resource types, but this patch authorizes only the approved owning-stack ARNs. A different resource check must stop for evidence/review; there is no changeSet wildcard or stack-set grant. No unsupported RoleArn condition is attached to tag actions.

Pinned CLI 2.1149.0, SHA-256 `38cbb3eef6c496a4f0f9af2f736e97e51c90d64e47ee9add5b9733b80c6ec586`, renders assembly tags and passes them into common create/change-set/update options. [Pinned local excerpts](pinned-cli-evidence.json) are checked against the historical review and current installed source. Synthesis still declares exactly env=dev, project=marathon-photo, task=P3-002. Client specifications reject removal or alteration of those required tags; IAM CreateAction conditions do not independently validate tag values.

The same managed document is attached as DeploymentActionRole identity policy and permissions boundary. Verification checks that attachment and denies a tag action if either layer is still v1. No attachment, trust, other policy or execution boundary changes.

## Scope and authorization proof

The only additions relative to v1 are 14 Effect/action/resource/condition atoms: two actions across seven stack ARNs, with their different parent lists. All prior policy content is identical when those two statements are removed. There are no removed v1 atoms. Against merged HEAD, the full deployment delta is 109 added / 13 removed atoms, preserving v1's legacy-mutation removal and limited inspection reads.

[987 tagging cases](tagging-authorization-cases.json) include 49 allowed action/parent/stack combinations; other parents, standalone/missing context, endpoint/account/partition mismatch, protected/legacy/lookalike stacks, change-set/stack-set/unrelated resources, and identity/boundary mismatch deny. Additional assertions preserve parent RoleArn and PassRole service restrictions. The existing 1,045 vectors and all five v1 test bodies retain their expectations: their tag negatives omit CreateAction and therefore still deny. Zero expectation updates were required.

The original 37 tests plus five v1 tests remain as an unchanged normalized source prefix; three new test bodies bring the suite to 45. The 1,029 historical vectors and 245 naming/action checks retain their results. This is finite local evaluation, not AWS simulation or proof of live provider behavior.

## Capacity and trade-off

The reviewer's combined statement is independently reconstructed in memory: 4,176 resolved characters, 1,968 spare. V2's separate parent sets cost an additional 798 characters: 4,974 resolved, 1,170 spare. The repeated exact resource list permits narrower UntagResource authorization without a broader wildcard. ExecutionBoundary stays 5,977 with 167 spare; all remaining policies and attachment counts are identical. Full counts are in [verification evidence](verification-evidence.json).

IR-01 is locally corrected, not independently closed or installed. Workflow findings, F2, snapshot lifecycle authorization, shared-role risk acceptance and all release/operation-specific approvals remain outstanding.
