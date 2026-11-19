# P3-002 dependency advisory status

**Rechecked 20 November 2026: unresolved; no risk exception or security approval.**

The pinned `aws-cdk-lib` **2.277.0** bundles `minimatch` **10.2.6**. The
[GitHub-reviewed GHSA-g3hv-75wg-m249 / CVE-2026-118764 advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249)
classifies the issue as moderate, lists versions >=7.0.0 and <11.0.1 as affected,
and identifies 11.0.1 as patched. The installed bundled copy is still affected;
the lockfile has not been changed to claim a remediation.

The refreshed online `npm audit --json` report identifies two moderate entries:
the vulnerable minimatch package and its `aws-cdk-lib` parent. These represent
one underlying advisory, not two separately fixed issues. There are no high or
critical findings in this report. `npm audit --audit-level=moderate` fails with
exit 1; the existing `--audit-level=high` CI threshold passes. A passing high
threshold is not remediation or approved risk acceptance.

## Exposure and limits of the local assessment

The advisory concerns attacker-controlled glob preprocessing when
`optimizationLevel >= 2`, with possible CPU/memory exhaustion. CDK/minimatch are
build/synthesis tools in this task. They are not bundled into the inline Python
Lambda shell, and that shell remains disabled. Default synth uses repository-owned
configuration and the test asset is synthetic. Future P3-005 asset paths/packages
must be reviewed before synthesis; do not accept untrusted glob patterns or assets.

These observations bound the intended use but do **not** establish that every CDK
call path is unreachable or non-exploitable. Passing TypeScript, assertion and
synthesis checks does not resolve the advisory. This implementing session has not
performed or approved an independent exploitability/security assessment.

## Follow-up required

- Obtain independent security review of the bundled dependency and actual CDK
  call paths, with findings tied to the reviewed head SHA.
- Prefer an upstream CDK release that bundles a patched minimatch, then update
  the lockfile through review and rerun clean install, audit, assertions and synth.
- Earlier local experiments found a targeted override did not replace CDK's
  bundled copy; the older CDK suggested by npm introduced additional findings in
  that evaluated install. Neither experiment is a validated fix. Do not force an
  unreviewed downgrade, mutate `node_modules` or suppress this advisory.
- Any risk acceptance must be explicit, scoped and attributable to the required
  reviewers/Phase 3 approval authority. None is recorded. Independent security
  review, full QA, hosted CI, exact-head human approval and `production_aws` remain
  separate gates; publishing a draft PR completes none of them.

The existing high-severity CI audit threshold is preserved for visibility while
the moderate finding remains prominently documented in the draft review. No AWS
bootstrap/deployment or worker activation is authorized by this status record.
