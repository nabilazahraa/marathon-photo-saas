# Marathon Photo product roadmap

When prioritizing work, ask: *does this directly help deliver Marathon Photo?*
Workflow tooling is added only when a named product task is concretely blocked.

## 1. Product roadmap (primary)
Marathon Photo is a multi-tenant sports photography platform for event organizers, photographers, verified participants and platform administrators. Its capabilities are:
- organization and event management, staff and permissions;
- registration rosters;
- bulk photo ingestion, processing and metadata;
- bib-number OCR, and authorized face matching with review;
- participant identity verification;
- discovery and galleries;
- packages, purchases and entitlements;
- secure delivery;
- platform administration.

The sources of truth are the SRS v1.0, schema v0.2, the FastAPI architecture decision and approved project-lead decisions (AGENTS.md).

| Phase | Product outcome | Task IDs |
|---|---|---|
| P0 | Documentation and architecture reconciliation, ending in an approved API draft and Phase 1 backlog | `P0-NNN` |
| P1 | Secure API foundation: a FastAPI backend for the real domain, with tenant isolation | `P1-NNN` |
| P2 | Organizer and event workspace | `P2-NNN` |
| P3 | Bulk photo ingestion and AI processing | `P3-NNN` |
| P4 | Participant discovery: the core MVP proof | `P4-NNN` |
| P5 | Commerce: purchases, downloads, financial controls | `P5-NNN` |
| P6 | Production hardening and launch | `P6-NNN` |

Capabilities, requirements, dependencies, constraints and acceptance criteria for each phase are in [`exec-plans/phase-delivery-plan.md`](exec-plans/phase-delivery-plan.md).

## 2. How product tasks are delivered
1. Plan bounded work in `tasks/P<n>-NNN.yaml` from phase acceptance criteria.
2. Implement in the documented paths, using a task branch when commits are requested.
3. Run the exact checks in the root README and record results in the phase progress document.
4. Obtain independent review and hosted CI evidence, then human approval before merge.

Task records distinguish local implementation from review and release. No custom
skills, task-selection scripts or subagent roles are installed in this checkout.
GitHub PRs become the durable release record when the work is committed and submitted.

## 3. Priority rules
- Product delivery takes precedence over workflow enhancements.
- Add workflow tooling only when a named product task is blocked or seriously slowed.
- Workflow changes never alter product requirements, schema, security or approval gates implicitly.
- When in doubt, deliver the product task through the documented GitHub workflow and record friction for later.
