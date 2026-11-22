# P3-002 dependency advisory status

**Rechecked 22 November 2026: F5 corrected locally; independent disposition pending.**

The follow-up pins `aws-cdk-lib` **2.278.0** (previously **2.277.0**).
Its published npm manifest declares `minimatch: ^11.0.9`, and a completely
clean locked install contains **11.0.9** at
`infra/node_modules/aws-cdk-lib/node_modules/minimatch/package.json`.
The [reviewed advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249)
lists versions below 11.0.1 (from 7.0.0) as affected; 11.0.9 is outside that range.
`npm ls aws-cdk-lib minimatch --all` confirms the installed dependency path.

A fresh online baseline audit reported two moderate entries for this one
advisory, exit **1** at the moderate threshold. After updating and running
`npm ci`, fresh `npm audit --audit-level=moderate` and JSON audits report
**zero vulnerabilities at every severity**, exit **0**. No override, suppression,
threshold change, forced audit fix or risk acceptance was used.

Other direct pins, including the CDK CLI **2.1149.0**, are unchanged. Required
CDK transitive/bundled changes are asset-awscli-v1 2.2.292 -> 2.2.297,
cloudformation-validate 1.14.0 -> 1.17.1, graceful-fs 4.2.11 -> 4.2.12 and
minimatch 10.2.6 -> 11.0.9, with bundled nonrecursive-glob-match 1.1.0 added.
No unrelated lockfile entries changed.

Build, all **23** infrastructure assertions, credential-free synthesis and the
offline bootstrap renderer pass. The entire application and restricted bootstrap
templates are identical to the committed baseline. The foundation differs only
by the separately requested N1 mapping authorization correction. See the
[22 November implementation report](../exec-plans/p3-002-security-followup-2026-11-22.md)
for exact differences, commands, hashes and remaining gates.

These are local implementation results, not independent security approval or
AWS validation. F1 and independent review/QA, hosted CI, exact-head human approval
and `production_aws` requirements remain. The original FAIL verdict has not been
superseded by an independent reviewer. Worker activation remains disabled.

## Historical unresolved status (20 November 2026)

The following records the prior investigation. Its unresolved dependency status
is superseded by the verified local update above; its exposure and governance
limits remain relevant.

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
