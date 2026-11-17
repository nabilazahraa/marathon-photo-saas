# Marathon Photo SaaS - handover to Nabila Zahra

**Handover date:** 16 November 2026 (Pakistan time)  
**Project lead:** Shaheer Tariq  
**Interim collaborator:** Nabila Zahra  
**Current milestone:** Pre-development; begin Phase 1 after contract/documentation reconciliation.

## Read these first

1. `00_START_HERE/Marathon_Photo_SaaS_Nabila_Handover_2026-11-16.pdf` - consolidated project and six-phase plan.
2. `01_REQUIREMENTS/Marathon_Photo_SaaS_SRS_v1_0.docx` - approved-in-conversation requirements baseline; the file itself retains an older **draft** label.
3. `02_CURRENT_ARCHITECTURE/ARCHITECTURE_CURRENT_FASTAPI.md` - current decisions that override Django references in older files.
4. `02_CURRENT_ARCHITECTURE/PHASE_DELIVERY_PLAN.md` - acceptance criteria and task sequence.
5. `03_DATABASE_V0_2/marathon_photo_schema_v0_2.sql` and `03_DATABASE_V0_2/database_validation_results.md` - authoritative database design and actual validation evidence.
6. `04_API_DRAFT/marathon_photo_openapi_v0_1.yaml` - route design **to be reconciled** with v0.2 before implementation.

## Status - what exists versus what does not

- **Done:** product requirements defined, six-phase roadmap agreed, FastAPI/Next.js/PostgreSQL/AWS direction chosen, v0.2 SQL and documentation produced, 6 SQL suites passed individually against real PostgreSQL 17.12 on Shaheer's machine.
- **Not done:** backend code, frontend code, SQLAlchemy models, application API tests, S3/SQS/Lambda/Rekognition integrations, deployment, production AWS resources, production data import, live payment integration, realistic load/recovery tests.
- **Not independently verified:** complete Python test-harness rerun after fixes, AWS MFA/budget configuration, documented granular participant biometric rights. Shaheer reports Sports in Pakistan authorized the pilot use of event images, participant data, and face recognition testing. Obtain the signed permission/scope evidence before handling the dataset.

## Immediate work for Nabila

1. Confirm handover access to project source and the AWS project account via her own identity; do not exchange passwords, production credentials, or database superuser secrets.
2. Read the PDF and baseline SRS; note open decisions in `PHASE_DELIVERY_PLAN.md`.
3. Align `marathon_photo_openapi_v0_1.yaml` with the validated v0.2 schema and FastAPI implementation approach, version the reconciled contract.
4. Create the Phase 1 repository/project structure and a **separate** `marathon_photo_dev_v0_2` database using schema v0.2; keep `marathon_photo_test_02` for tests. Do not overwrite existing v0.1/dev data without a reviewed plan.
5. Implement narrow, testable FastAPI foundation with SQLAlchemy 2.x, least-privilege roles, transactional tenant context, and automated negative tenant-security tests.

## Critical distinctions

- `marathon_photo_schema_v0_2.sql` is **authoritative** for database structure; `marathon_photo_schema_v0_1.sql` is history only.
- `ARCHITECTURE_CURRENT_FASTAPI.md` overrides the original `marathon_photo_aws_architecture_v0_1.md`, whose **Django + DRF passages are obsolete**.
- Phase 3 can develop and test AWS integrations in a controlled nonproduction environment. Phase 6 covers production-grade deployment/hardening, not the first moment AWS is used.
- Payments and final biometric operating-policy choices were deliberately deferred until the end-to-end core photo discovery flow has been proven. Face features against real participants still require verified applicable authorization and consent controls; no feature flag should bypass database safeguards.
- The January 2027 race date appears in the draft SRS as a **target**, not a confirmed delivery promise.

## Contents of this package

| Folder | Purpose |
|---|---|
| `00_START_HERE` | Handover PDF and this README |
| `01_REQUIREMENTS` | Original SRS DOCX |
| `02_CURRENT_ARCHITECTURE` | Corrected architecture decision and detailed phases |
| `03_DATABASE_V0_2` | Production-oriented SQL design, database documentation and executable tests |
| `04_API_DRAFT` | Initial OpenAPI contract |
| `05_HISTORICAL_REFERENCE` | Earlier v0.1 schema, ERD and AWS architecture, intentionally not canonical |

## Do not put in this handover ZIP

Production participant datasets, selfies, photos, secrets, tokens, database passwords, AWS access keys, and payment-provider credentials. Move these only via agreed secure access paths if/when authorized.

