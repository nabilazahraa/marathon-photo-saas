# P3-002 GitHub protection requirements

Recorded 20 November 2026. Target: `nabilazahraa/marathon-photo-saas`, branch
`main`, PR #13. **Not enabled by this implementation. No settings were changed.**

The user supplied the independent security review of head
`1e72a7ac771514496ac5548702e76fc6616b1b85` against
`7834389266903f1895e2646480b0dad6e0edaf62`: FAIL, two High and three Medium,
no Critical. F1 is an existing repository configuration defect. The review found
`protected: false`, protection disabled, no required checks and no rulesets.
In this remediation session, read-only GitHub API queries reproduced
`protected: false`, `protection.enabled: false`, an empty check list,
HTTP 404 for classic protection and `[]` for effective `main` rules. The ruleset
inventory request could not be completed; no separate claim about its contents
is made. Remote configuration still blocks security closure.

## Exact administrator configuration

After explicit authorization, an administrator must configure an active classic
protection rule targeting exactly `main`, or an equivalent **active/enforced**
ruleset with no bypass actors. A workflow file alone enforces none of this.

| Setting | Required value |
|---|---|
| Require a pull request before merging | Enabled; no direct pushes |
| Required approving reviews | At least **1** non-author, independent reviewer |
| Dismiss stale approvals when new commits are pushed | Enabled |
| Require approval of the most recent reviewable push | Enabled; approver must differ from last pusher |
| Require status checks | Enabled, exact job context **`checks`** |
| Expected source for `checks` | **GitHub Actions**; verify/select the app source, not any status producer |
| Require branches up to date before merging | Enabled (`strict: true`) |
| Require conversation resolution | Enabled |
| Do not allow bypassing the above settings | Enabled, including administrators |
| Allow specified actors to bypass required PRs | Disabled / empty |
| Allow force pushes | Disabled |
| Allow deletions | Disabled |
| Lock branch / require linear history | Not required; neither substitutes for review gates |
| Required deployments | No deployment environment invented; `production_aws` remains a separate owner gate |

On organization repositories, restrict direct push/dismissal permissions to
explicitly approved administrators without a review bypass. This repository is
currently personal; organization-only UI features may be unavailable. Enforce
PRs for every actor, including administrators, and audit review dismissals.
If the private-repository plan does not support enforcement, upgrading the plan
or moving to an appropriately governed repository requires an owner decision.
An unavailable feature is a blocker, not permission to rely on convention.

One GitHub approval is the platform minimum, **not** proof of every project gate.
Before a human merge, separately record independent security review disposition,
independent full QA, green hosted `checks` for the reviewed head and Shaheer's
explicit final approval naming that head SHA. GitHub cannot accept an author's
approval of their own PR; an exact-head owner decision can be recorded separately
without substituting for the independent approval. Substantive later changes
invalidate prior approval. `checks` must aggregate API/database, web, secrets and
infra success; skipped/failing prerequisites must not pass the aggregate.

## Verification evidence required

An authorized administrator must save sanitized, timestamped responses from:

```text
GET /repos/nabilazahraa/marathon-photo-saas/branches/main
GET /repos/nabilazahraa/marathon-photo-saas/branches/main/protection
GET /repos/nabilazahraa/marathon-photo-saas/rulesets
GET /repos/nabilazahraa/marathon-photo-saas/rules/branches/main
```

Inspect effective enforcement and bypasses, strict check context/source, review
count, stale/latest-push review requirements, admin enforcement, conversations,
force pushes and deletions. Record the rule ID and independently verify that an
unapproved PR/direct update would be blocked, without an unauthorized push to
`main`. Do not infer protection from a green PR, `mergeable: true`, a draft flag
or a screenshot of an unsaved rule. This session made read-only requests only.

Sources: [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches),
[branch protection settings](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule),
[project governance](../exec-plans/phase-3-governance.md).
