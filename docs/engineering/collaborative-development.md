# Collaborative development

Codex reads the root [AGENTS.md](../../AGENTS.md); Claude Code imports it through
[CLAUDE.md](../../CLAUDE.md). Both tools use the same source documents and commands in
[README.md](../../README.md). Read the task and phase acceptance criteria before editing.

Project lead: Shaheer Tariq. For Phase 3, Shaheer owns implementation, API/schema
decisions, review coordination, owner-only gates and final human approvals, per
the active-conversation decision of 20 November 2026 and
[Phase 3 governance](../exec-plans/phase-3-governance.md). Nabila (`nabilazahraa`)
does not participate in Phase 3; her earlier decisions and approvals remain
historical evidence. Assignments for other phases are not changed here.
The current checkout was supplied with documents and no Git commits, task tooling,
custom skills or custom subagent definitions. Do not assume those tools exist.

Use one implementation owner per task. Parallel human sessions must use separate
branches/worktrees. Create task branches when making commits; never commit to main.
Prefix task commits with the task ID. The Phase 1 implementation is submitted through a PR at the project owner’s
request. Independent review and human merge approval remain required.

Task records in `tasks/` describe scope, dependencies, checks and delivery state.
`implemented` means local code exists; it does not imply independent review, hosted
CI or human release approval. Record results in the phase progress document.
Security and schema work requires independent review and full QA before merge.
The implementing session cannot provide its own independent approval.
Shaheer must arrange separate independent security review and QA for work he
implements. His final human approval cannot replace those reports, hosted CI,
or a separately recorded owner-only `production_aws` approval. The ownership
decision authorizes none of these release/deployment actions by itself.

Use `python3 scripts/check_repo.py` and the component checks from README.
The required aggregate CI status is `checks`. Configure branch protection through a
repository administrator; adding a workflow does not configure remote protection.
P3-002's [exact protection requirements](../architecture/p3-002-github-protection.md)
record the 20 November 2026 read-only verification: `main` is unprotected and has
no effective rules. Administrator configuration and independent verification are
still required; this document does not enable protections or approve a merge.
