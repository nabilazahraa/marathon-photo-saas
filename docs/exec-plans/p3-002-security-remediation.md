# P3-002 security remediation evidence

## Local follow-up (22 November 2026)

The authorized follow-up in `E:\marathon\marathon_photo_app_p3_002_security`,
branch `task/P3-002-security-followup`, starts from unchanged HEAD
`69c87d4915fe982f0b38d128e4a021baee37dd75` and a clean working tree.
It corrects **N1** locally by splitting Lambda mapping creation from lifecycle
operations, requiring the exact approved worker ARN and region in both grants.
It addresses **F5** locally with CDK **2.278.0**, verified installed bundled
minimatch **11.0.9** and a fresh moderate-threshold audit with **zero findings**.

The [detailed follow-up report](p3-002-security-followup-2026-11-22.md) records
verification and precise template differences. The application (72 resources)
and restricted bootstrap (8 resources) templates are identical to the committed
baseline. Only the first foundation execution policy changes; all other
foundation policies, trust and both PassRole relationships remain unchanged.

This supersedes the older unresolved F5 local status below and in the unchanged
historical task YAML. Task dependencies and release gates are unchanged. The
original independent **FAIL** remains: F1 administrator enforcement, F2 independent
review/AWS validation, F3/F4 review and authorized live evidence, independent full
QA, new-head hosted CI, exact-head human approval and separate AWS approvals are
still outstanding. This implementing session grants no independent finding closure
or deployment readiness. No GitHub repository operation, AWS operation, staging, commit or
publication is authorized or performed by this follow-up.

## Historical remediation and publication evidence (20 November 2026)

**20 November 2026. Remediation and publication evidence; not independently approved or deployed.**
Workspace: `E:\marathon\marathon_photo_app_p3_002`.
Branch: `task/P3-002-dev-aws-stack`.
PR: [#13](https://github.com/nabilazahraa/marathon-photo-saas/pull/13).
Original reviewed HEAD: `1e72a7ac771514496ac5548702e76fc6616b1b85`;
base `7834389266903f1895e2646480b0dad6e0edaf62`.
The first remediation pass below was uncommitted/unpublished, as requested.
The subsequent explicit publication request authorizes committing/pushing the
remediation and updating draft PR #13. Its exact new head and hosted CI result
are recorded in that PR. No GitHub setting, AWS resource, outbound message,
merge, bootstrap or deployment is authorized or performed by publication.

## Independent review source and disposition

The user supplied the full independent review in the active conversation on
20 November 2026, after local and PR searches found no report attachment. It
reviewed all 44 files at the published head against the base above. Its verdict
is **FAIL, two High and three Medium, no Critical**, and grants no deployment
approval. The supplied review independently reproduced 13 assertions/build/synth,
the old template hash `c1853a90942c172085d1c4e74e77bc51c872227c9627ea5e8a263a32c8135eaa`,
repository/frozen hashes, governance preservation and old-head hosted CI success.
It did not rerun the full application/database suites or a fresh online install;
it explicitly rejected offline zero-audit output as clearance. Those limits are
preserved. No reviewer identity or new independent verdict is invented here.

| Finding | Original evidence / impact | Local disposition and open work |
|---|---|---|
| **F1 High: GitHub enforcement** | `main` unprotected, no required checks/rules; writers could bypass documented gates. Existing repository configuration, not a PR regression | Reproduced through read-only API metadata and empty effective rules; exact configuration documented. **Open:** administrator authorization, settings change and independent verification; none enabled here |
| **F2 High: bootstrap authority** | Default pinned CLI bootstrap permits AdministratorAccess and account trust; runtime IAM does not constrain deployment power | Offline restricted foundation/bootstrap templates now define policies, exact operator trust, boundaries, assets and both PassRole hops. **Design prepared, not closed:** independent policy review, approved operator identity/effective permissions and authorized AWS validation remain required |
| **F3 Medium: retained transport policies** | Four S3/SQS TLS policy resources were deleted while resources/data remained | **Corrected locally:** all four policies retain on deletion/replacement, asserted against their own retained resources. Teardown/replacement custody documented. AWS behavior is not live-tested; independent re-review still required |
| **F4 Medium: no recipient** | Budget/alarms reached a topic with zero subscribers; disabled-stack deployment already incurs charges | **Configuration corrected locally:** required private approved email/reference, one parameterized subscription, retained budget/topic/policy/subscription. **Delivery outstanding:** approval, confirmation request authorization, actual confirmation, independent initial billing coverage and budget/operational delivery evidence |
| **F5 Medium: minimatch** | Bundled 10.2.6 affected by GHSA-g3hv-75wg-m249; high-only CI threshold accepts moderate issue | **Open:** latest CDK remains affected; patched override ineffective; suggested downgrade introduces high findings. No compatible patched bundle identified, suppression or risk acceptance applied |

The implementing session cannot close independent findings by passing local tests.
The original FAIL verdict remains until a separate reviewer dispositions the
remediation. Independent full QA and owner-only gates also remain outstanding.

## Original remediation inventory (19 files)

| Path | Change |
|---|---|
| `infra/lib/dev-stack.ts` | Retain four transport policies; fixed/path-scoped runtime roles with external boundary; fixed five secret names for exact boundary resources; required NoEcho alert email and approval reference; parameterized subscription; retain budget/SNS delivery path and order budget creation after topic policy/subscription |
| `infra/lib/bootstrap-plan.ts` (new) | Pure offline version-34 renderer; eight foundation policies and eight bootstrap resources; exact principal trust, bounded deployment/execution/file publishing, disabled lookup/image roles, retained private encrypted asset bucket and TLS policy |
| `infra/bin/bootstrap-plan.ts` (new) | Writes only ignored offline JSON plans; no AWS SDK or subprocess bootstrap invocation |
| `infra/test/dev-stack.test.ts` | Two added tests plus strengthened existing budget/secret checks; deletion/replacement policy retention, own-resource attachments, bounded role identities, exact secret names, required destination and shared alarm/budget delivery path |
| `infra/test/bootstrap-plan.test.ts` (new) | Six regressions for contract/trust, boundaries, PassRole, escalation restrictions, asset controls, quotas and dangling references |
| `infra/package.json` | Offline `bootstrap:plan` script; pinned dev-only YAML parser 2.9.1; npm formatting |
| `infra/package-lock.json` | Only matching YAML parser entry/root development dependency added; CDK/minimatch unchanged |
| `infra/README.md` | Offline plan command, security status, initial alert-delivery requirements and retained controls |
| `docs/architecture/p3-002-github-protection.md` (new) | Exact required administrator settings, verification procedure and observed disabled protection |
| `docs/architecture/p3-002-bootstrap-security.md` (new) | Roles/trust/policies/boundaries, escalation analysis, asset controls, future gated commands and live-validation limitations |
| `docs/architecture/dev-aws-stack.md` | Initial destination/confirmation and independent billing coverage; retained security/cost custody; secret naming/boundaries, bootstrap reference and cost implications |
| `docs/architecture/p3-002-dependency-advisory.md` | Fresh registry/install/audit experiments, failed override and unsafe downgrade; explicit unresolved status and exception requirements |
| `docs/engineering/collaborative-development.md` | Links exact remote protection requirements; does not claim enforcement |
| `docs/exec-plans/phase-3-governance.md` | Records original FAIL, fresh disposition requirements and local-only authorization; all approval authorities preserved |
| `docs/exec-plans/phase-3-progress.md` | Remediation progress and unresolved release/deployment blockers |
| `docs/exec-plans/p3-002-local-verification.md` | Links this current remediation evidence; older validation remains historical |
| `docs/exec-plans/p3-002-security-remediation.md` (new) | This source/disposition/inventory/verification/manual-action record |
| `tasks/P3-002.yaml` | Implementation paths, current local results and honest remaining evidence; risk/dependencies/acceptance/gates unchanged |
| `README.md` | Links remediation status and initial destination/confirmation requirements |

No Phase 2 application source, migrations, frozen SQL/suites, API contracts,
`AGENTS.md`, workflow, scan suppression or other Phase 3 task is changed. No
application implementation for P3-003/P3-004/P3-005/P3-009 was invented.

## Verification and practical limits

| Check | Result |
|---|---|
| `npm ci --ignore-scripts --offline=false --cache .npm-cache` | Passed clean locked install; online audit remains nonzero at moderate severity. No dependency lifecycle scripts needed for build/test/synth |
| `npm run build` / build within `npm test` | Strict TypeScript compilation passed |
| `npm test` | **21 passed, zero failures/skips:** 15 stack tests and six bootstrap-plan tests |
| `npm run synth` | Passed with no lookups; **72** application resources. Credential env removed in the verification process, nonexistent config/credential paths/profile selected, metadata disabled. No AWS call or bootstrap |
| `npm run bootstrap:plan` | Passed offline; foundation **8** managed policies, bootstrap **8** resources (five IAM roles, asset bucket/policy, SSM version). Generated JSON stays ignored |
| CloudFormation lint 1.60.1 | All three templates: no errors. One existing CDK-generated **W3005** redundant worker role dependency; warning retained/visible, error-only failure threshold passes |
| Bootstrap policy tests | Managed-policy quota, exact PassRole resources/service conditions, mandatory runtime boundary, no boundary removal/foundation modification grants, disabled roles and no dangling references passed |
| Semantic baseline comparison | Re-rendered published source offline; ignoring CLI path metadata, existing resource changes are only four transport-policy retention settings, three role names/paths/boundaries, five secret names and budget/SNS retention/dependency. Only added application resource is the parameterized SNS subscription. Network/RDS/Lambda/queue/bucket content and runtime inline grants otherwise unchanged |
| `python scripts/check_repo.py` | Passed repository conventions/task YAML/frozen v0.2 hashes |
| Structured task comparison | All **23** P3 tasks retain status, owner, risk, dependencies, acceptance, allowed paths, verification and approval/release gates |
| Online infrastructure audit, high threshold | Exit **0**, no high/critical findings; not clearance for the moderate advisory |
| Online infrastructure audit, moderate threshold | Exit **1**, expected unresolved finding: **two moderate package entries for one minimatch advisory** |
| Fresh isolated patched override | Requested 11.0.9; actual bundled minimatch still **10.2.6**, same two moderate reports; rejected |
| Fresh isolated npm-suggested CDK 2.239.0 | **Four high, one moderate** package findings; rejected, not installed in project |
| Gitleaks 8.30.1 / file hygiene | Exact changed/new-file snapshot scanned with redaction; no leaks. Public npm lockfile URLs have no embedded credentials. No env, key, database, binary or generated-output candidate; no new suppression |
| `git diff --check` / index | Passed whitespace; no staged changes, no new commit. HEAD remains published SHA above |

The 84-unset-CDK-feature-flags notice is informational and unchanged. No database
was created/accessed and no application/web suites were rerun in this remediation
session because their source/dependencies/schema are unchanged. Historical full
local verification and old-head CI do **not** supply independent full QA or
new-head hosted CI for these unpublished changes.

Current ignored artifact SHA-256 values:

```text
Application template (72 resources):
9ee7d1ebc39373f8724be6c32ac64a5aadb41df0e54694dfdc500c4f63943d11
Security foundation (8 resources):
b560ac867eda0acf9b369e82ae8e0d8834569582b723697b8bf09f372fa307f5
Restricted bootstrap (8 resources):
a71c525a8331799f4486fe0ceb57ca2cc3bccfba9c3fb79818132b2c6a903814
```

## Required manual actions and remaining deployment blockers

1. Authorize a repository administrator to apply and independently verify the
   [exact GitHub protection settings](../architecture/p3-002-github-protection.md).
   No remote settings were modified here; F1 remains open.
2. Independently review the [restricted bootstrap proposal](../architecture/p3-002-bootstrap-security.md),
   name/verify the exact permitted operator(s), foundation administration and
   effective policies; authorize any future AWS policy validation separately.
   Verify service-linked-role/resource-provider/tagging/rollback compatibility and
   positive/negative IAM simulations. No AWS policy validation or trust inspection
   is asserted to have occurred. F2 remains a proposed design pending disposition.
3. Shaheer must approve the USD **150** budget, destination, outbound subscription
   confirmation request and delivery checks before initial cost-incurring
   deployment, including independent billing notification coverage for the
   confirmation window. No email address or approval is supplied/invented here.
   Confirm the actual SNS subscription and verify topic, CloudWatch and Budgets
   delivery under separate authorization. Keep retained notification/security
   controls assigned to an operator after teardown. F4 live evidence is absent.
4. Obtain a compatible verified dependency fix or explicit scoped security/owner
   exception for [F5](../architecture/p3-002-dependency-advisory.md), including
   version/head, scope, input restrictions, expiry/recheck date and follow-up owner.
   No acceptance, suppression or universal non-exploitability claim exists.
5. Obtain independent remediation re-review and **full QA**, later new-head hosted
   CI and Shaheer's exact-head final approval. The subsequent publication request
   does not approve findings; do not infer new CI/review outcomes from the old head.
6. Record separate `production_aws` approval for foundation, bootstrap and
   application deployment in the approved non-production account/`us-east-1`, with
   cost/IAM/network/template/asset scope. Then perform any expressly authorized
   cloud changes through the documented manual sequence; this session stops local.
7. Preserve P3-003/P3-004/P3-005/P3-009 integration gates, hosted RDS migration,
   LOGIN/RLS/TLS/restore evidence, independent retention/deletion obligations and
   real-data/biometric approvals. Worker concurrency remains zero and event source
   disabled. No production access or real dataset is authorized.

Budget amount and thresholds remain **USD 150 / 50%-75 / 80%-120 / 100%-150**,
requested by Shaheer Tariq on **20 November 2026**. Existing idle planning estimate
USD 56.08/month and 2,000-photo example USD 60–65/month are unchanged historical
assumptions, plus variable notification/request costs. Budgets are warnings, not
spending caps. Approval of those costs and live delivery is still outstanding.

## Publication follow-up (20 November 2026)

The user authorized committing and pushing this remediation to the existing PR
branch, updating draft PR #13 and monitoring new hosted CI. Branch protection is
assigned separately to the repository administrator and is not claimed enabled.
The original 19-file remediation plus the requested
[deployment-readiness checklist](p3-002-deployment-readiness.md) form the **20-file
publication change set**; no additional infrastructure or application scope is
introduced. The checklist provides the real development stack sequence, approvals,
permissions, private inputs, exact future commands and post-deployment checks.

Publication verification repeated the clean locked install, strict TypeScript
build, all 21 tests, credential-free synth, offline plan rendering, semantic
baseline comparison, template lint and online audit. The hashes/counts above are
unchanged. Moderate audit failure remains expected and unresolved; all independent
review/QA and owner approval gates retain their prior status. New-head hosted CI
must be observed after push and recorded in PR #13; no old-head success is reused.
