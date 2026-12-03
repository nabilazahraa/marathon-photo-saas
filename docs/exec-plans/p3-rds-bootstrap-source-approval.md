# Minimum RDS bootstrap source exception — local application approved

The owner's current instruction requires explicit approval before unavoidable
historical SQL changes. On 3 December2026 the owner explicitly answered
“Approve these six local source changes” to the linked exact six-file proposal.
That patch has now been applied locally. The frozen baseline/suites stay unchanged.

The exact proposal is `p3-rds-bootstrap-guard-changes.patch`; raw before/candidate
and canonical LF SHA256 values are in `p3-rds-bootstrap-guard-hashes.json`.
Runtime verification normalizes CRLF to LF, and six explicit Git attributes pin
these source files to LF. This preserves the approved logical patch across
Windows/Linux checkouts; frozen files retain their original byte contract.
It changes only the
role-membership predicate in six historical files: 0008, 0010, 0011, 0012, 0013,
0014. It does not change schemas, policies, function bodies, grants to runtime
principals, migration revision numbers or the frozen schema/suites.

The guards still reject every relationship where a definer role is a member,
and every incoming membership except two PostgreSQL17 creator/self-grant shapes
held by the current, authenticated `marathon_initializer` session. That role must
be LOGIN/CREATEROLE, NOSUPERUSER/NOBYPASSRLS/NOCREATEDB/NOREPLICATION. Neither a
custom GUC nor a client field activates the exception. No runtime principal or
the persistent bootstrap operator qualifies.

The operator precreates only the five baseline groups, a NOLOGIN schema owner
and a short-lived initializer with a random in-memory password. The initializer
executes the frozen baseline and every Alembic revision through0016, using
`createrole_self_grant='set, inherit'` to perform legitimate ownership transfers.
After replay, the operator temporarily gains membership to reassign initializer
objects to `marathon_schema_owner`, removes its grants with DROP OWNED, drops the
initializer and revokes temporary schema-owner authority. It retains only SELECT
on the migration-version table and ADMIN-only creator rights on roles it created.
Runtime LOGINs are created afterward with only their matching NOLOGIN group.

Every definer role must then have **zero incoming and outgoing memberships**.
The existing API principal checks and all worker startup checks remain unchanged.
No persistent definer-membership exception or administrator runtime connection is
introduced. Failure disables the temporary LOGIN and preserves partial state for
explicit operator recovery; initialization never resets an existing database.

A real, separate PostgreSQL17 test under NOSUPERUSER/NOBYPASSRLS/CREATEROLE
credentials successfully replayed the candidate release through0016 and passed
actual API validation, worker validation/cleanup and bib-matching startup checks.
The initializer refuses before schema/role writes if any of the six hashes fails
the approved contract. The dedicated test now replays the actual branch sources
and separately tests a modified disposable copy's before-write refusal.
The initializer has no command-line switch that skips or substitutes guards.

Approval recorded is permission to apply this exact six-file historical source
exception locally. It is **not** independent security/QA approval, exact-head
release approval or permission to initialize RDS/deploy AWS. Those gates remain.

References: [PostgreSQL17 role creation](https://www.postgresql.org/docs/17/role-attributes.html),
[role grant options](https://www.postgresql.org/docs/17/sql-grant.html),
[RDS master role](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.Roles.rds_superuser.html).
