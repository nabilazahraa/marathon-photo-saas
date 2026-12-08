"""One reviewed literal-asterisk warning; every other finding fails closed."""

from phase4_contract import ACCOUNT, REGION, canonical, require

RUNTIME_ID = (
    "SecurityFoundation",
    "RuntimeBoundary",
    f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary",
)
REVIEWED_STATEMENT = {
    "Sid": "OriginalConditionalDeletes",
    "Effect": "Allow",
    "Action": ["s3:DeleteObject"],
    "Resource": "arn:aws:s3:::marathonphotodev-originals*/originals/*",
    "Condition": {
        "StringEquals": {"aws:RequestedRegion": REGION, "s3:ResourceAccount": ACCOUNT},
        "Null": {"s3:if-match": "false"},
        "StringNotEquals": {"s3:if-match": "*"},
    },
}
LOCATION_PATH = [
    {"value": "Statement"},
    {"index": 1},
    {"value": "Condition"},
    {"value": "StringNotEquals"},
    {"value": "s3:if-match"},
]


def reviewed_location(document):
    statements = document.get("Statement")
    require(
        isinstance(statements, list)
        and len(statements) > 1
        and all(isinstance(s, dict) for s in statements)
        and canonical(statements[1]) == canonical(REVIEWED_STATEMENT)
        and sum(s.get("Sid") == "OriginalConditionalDeletes" for s in statements) == 1,
        "conditional_delete_invariant_changed",
    )
    text = canonical(document).decode()
    statement = canonical(REVIEWED_STATEMENT).decode()
    require(text.count(statement) == 1, "ambiguous_reviewed_statement")
    # Access Analyzer spans include the JSON quotes. The exact request is canonical,
    # single-line ASCII JSON, so columns and byte/character offsets are identical.
    fragment = '"StringNotEquals":{"s3:if-match":"*"}'
    start = text.index(statement) + statement.index(fragment) + fragment.index('"*"')
    return {
        "path": LOCATION_PATH,
        "span": {
            "start": {"line": 1, "column": start, "offset": start},
            "end": {"line": 1, "column": start + 3, "offset": start + 3},
        },
    }


def validate_result(identity, document, result):
    """Do not paginate past findings or accept a response missing its findings list."""
    require(
        isinstance(result, dict)
        and set(result) <= {"findings", "nextToken", "ResponseMetadata"}
        and isinstance(result.get("findings"), list)
        and ("nextToken" not in result or result["nextToken"] is None),
        "incomplete_policy_validation",
    )
    # Check this invariant even if the service ever returns zero findings.
    expected = reviewed_location(document) if identity == RUNTIME_ID else None
    findings = result["findings"]
    if not findings:
        return
    require(identity == RUNTIME_ID and len(findings) == 1, "unresolved_policy_validation_finding")
    finding = findings[0]
    require(
        isinstance(finding, dict)
        and set(finding)
        <= {"findingType", "issueCode", "locations", "findingDetails", "learnMoreLink"}
        and finding.get("findingType") == "WARNING"
        and finding.get("issueCode") == "WILDCARD_WITHOUT_LIKE_OPERATOR"
        and canonical(finding.get("locations")) == canonical([expected]),
        "unresolved_policy_validation_finding",
    )
