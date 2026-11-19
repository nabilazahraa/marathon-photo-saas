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

The F5 security-remediation investigation on **20 November 2026** queried the
public npm registry and performed fresh isolated installs/online audits:

| Candidate | Verified result |
|---|---|
| Latest upstream `aws-cdk-lib` | Registry `latest` is still **2.277.0**; dependency constraint `minimatch: ^10.2.6`, bundled 10.2.6 |
| Patched standalone minimatch | Registry latest **11.0.9**, Node `20 || >=22`; exists but is outside CDK's declared major range |
| Targeted `aws-cdk-lib -> minimatch: 11.0.9` override | Fresh isolated install still contained bundled **10.2.6**, and online audit still reported the same two moderate entries; rejected as ineffective |
| npm-suggested CDK **2.239.0** downgrade | Fresh isolated online audit reported **5 package entries: 4 high, 1 moderate**, including CDK command-injection, minimatch/brace-expansion and other transitive findings; rejected as a security regression |

The probe installs were confined to ignored task tooling and were not applied to
the project lockfile. No compatible patched upstream bundle was identified. No
override, forced downgrade, vendored tarball, `node_modules` patch, audit ignore,
severity reclassification or new suppression is shipped. The added pinned YAML
2.9.1 development dependency parses the trusted local bootstrap template; it does
not replace CDK's separate bundled minimatch. Full project audits were rerun after
the final locked install; offline zero-vulnerability output is not used as evidence.

The independent review supplied by the user observed two instrumented minimatch
calls in the old head's tests; neither selected optimization level 2 or entered
vulnerable preprocessing. That is **reviewer-reported old-head evidence**, not a
new instrumented test or proof of universal safety. The new bootstrap planner also
uses repository-controlled inputs and a pinned local template, but the broader
exposure limitations above still apply. Do not synthesize untrusted patterns or
worker assets.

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

If an upstream fix remains unavailable, independent security review must evaluate
the actual call paths and proposed controls, and Shaheer must explicitly record
any permitted exception with advisory/version, exact head, tooling-only scope,
asset/input restrictions, expiry/recheck date, monitoring owner and replacement
trigger. This session grants none of that acceptance. F5 remains open and blocks
security sign-off; a passing high-threshold audit is not clearance.

The existing high-severity CI audit threshold is preserved for visibility while
the moderate finding remains prominently documented in the draft review. No AWS
bootstrap/deployment or worker activation is authorized by this status record.
