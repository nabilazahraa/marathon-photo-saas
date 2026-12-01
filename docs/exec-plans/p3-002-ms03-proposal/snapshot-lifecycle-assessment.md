# RDS snapshot lifecycle authorization: deployment blocker

25 November 2026, Asia/Karachi. Scope: proposed `MarathonPhotoDevDatabase`, fresh DB identifier `marathonphotodev-database-v1`, PostgreSQL 17.11. No AWS calls, lifecycle operation or policy change. F2 remains open.

## Pinned local evidence

The existing local public-provider manifest pins the archived AWS RDS provider source to commit `5a410e843efb90076c1c4d322707bc989e5a058b`. `rds-DeleteHandler.java` raw SHA-256 is `1a132ee1df33d2962990886aaa2539c15a7d32ecde7ca14f4e50abcb9cab78e1`; the file and manifest remain unchanged under `infra/.tools/p3-002-remediation/public-evidence/`. Source: [pinned AWS DeleteHandler](https://github.com/aws-cloudformation/aws-cloudformation-resource-providers-rds/blob/5a410e843efb90076c1c4d322707bc989e5a058b/aws-rds-dbinstance/src/main/java/software/amazon/rds/dbinstance/DeleteHandler.java).

The handler selects snapshot creation from the request's snapshot flag, considering replica/cluster exclusions, then constructs an identifier through IdentifierFactory using stack identity, a snapshot-marked logical resource identifier and client request token, with a 255-character bound. It fetches the existing DB before deciding and passes the selected identifier through a translator to DeleteDBInstance. This is evidence **against deriving a safe snapshot permission from the explicit DB instance identifier**. It does not prove the currently selected us-east-1 implementation or a stable final/replacement namespace. The local collection does not include that factory or translator; normalization, truncation, suffix/idempotency details and equivalence of regional handler paths cannot be certified from these files.

The pinned local DBInstance schema at `infra/.tools/p3-002-fifth-deployment-audit/schemas/aws-rds-dbinstance.json` has raw SHA-256 `c6b4684c12d07a97acce24f467126e6089c48896901da6e976ef5ced6d84d569`. Its delete handler declares AddTagsToResource, CreateDBSnapshot, DeleteDBInstance and DescribeDBInstances. It has no `FinalDBSnapshotIdentifier` property. The historical describe-type artifact (hash `2640cdd49f1ae12e2efd847a9e0578b8f68a74968795282d16d1044dfa943444`) embeds the same schema but does not bind the archived source commit to a deployed regional version. No fresh registry query was made.

The baseline/proposal application template is unchanged: DeletionProtection is true; DeletionPolicy and UpdateReplacePolicy are both Snapshot. ADR names are future contracts; neither the explicit identifier nor the seven extracted stacks has been implemented.

## Official documented lifecycle and authorization

CloudFormation's snapshot deletion policy applies when removing a supported resource; its replacement snapshot policy applies to the old physical resource during replacement. These are distinct lifecycles and require separate verification. [DeletionPolicy](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-attribute-deletionpolicy.html), [UpdateReplacePolicy](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-attribute-updatereplacepolicy.html).

The DBInstance property `DBSnapshotIdentifier` is a restore input, not a configurable final-snapshot name. A custom DB identifier also prevents replacement under that same name; a reviewed new name/cutover plan is needed. [DBInstance reference](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-rds-dbinstance.html).

DeleteDBInstance accepts a final snapshot identifier when snapshotting deletion; CreateDBSnapshot requires an explicit snapshot identifier for its separate operation. These API inputs do not establish CloudFormation's generator. [DeleteDBInstance API](https://docs.aws.amazon.com/AmazonRDS/latest/APIReference/API_DeleteDBInstance.html), [CreateDBSnapshot API](https://docs.aws.amazon.com/AmazonRDS/latest/APIReference/API_CreateDBSnapshot.html).

The RDS authorization table scopes DeleteDBInstance to a DB resource. CreateDBSnapshot requires **both** DB and snapshot resources; snapshot tagging has its own resource authorization. A handler's declared action list does not prove the active request sequence, tolerated denials or precise name scope. [RDS authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_rds.html).

## Assessment and disposition

| Lifecycle | What can be established offline | Remaining evidence |
|---|---|---|
| Fresh instance create | Proposed DB/subnet/parameter names fit existing execution grants and boundary | Applicable F2/provider prerequisites, collision and effective-policy checks |
| Delete with Snapshot | Baseline requests snapshot behavior; existing schema advertises snapshot/delete/tag actions | Current provider/source equivalence; exact generated snapshot identity and authorization sequence; deletion protection and custody approvals |
| Replacement with Snapshot | Old resource receives replacement retention policy; same explicit instance name cannot be reused as a replacement | Independent replacement name/cutover/restore plan; old/new identity custody; final snapshot generator under replacement request |
| Failed create/rollback/retry | Historical source has conditional snapshot selection and callback-based stabilization | Active flags, partially created states, token stability, retry naming and failure semantics |
| Restore and later snapshot deletion | No new permissions or procedure proposed | Separate restore proof and owner retention_deletion approval; no DeleteDBSnapshot grant inferred |

Existing execution identity allows `snapshot:marathonphotodev-*` for the enumerated database infrastructure actions; ExecutionBoundary is the unchanged regional action ceiling. **Coverage of provider-generated final/replacement snapshots is not established.** All snapshot grants remain exactly as baseline; the proposal adds no name pattern, tag substitute, broader action or `snapshot:*` grant. A database-name prefix test cannot resolve this blocker.

To unblock later work: establish the applicable provider/version/handler contract through separately authorized evidence, trace the complete generator and translator plus final/replacement/rollback inputs, derive the narrowly necessary scope for each API, review both identity/boundary intersections and all affected conditions, verify lifecycle/recovery under an approved synthetic environment and record the separate retention/deletion decision. If those facts remain unavailable, do not deploy. Do not bypass the blocker by skipping the final snapshot, removing protection, changing Snapshot to Delete/Retain or adding speculative wildcard permissions.
