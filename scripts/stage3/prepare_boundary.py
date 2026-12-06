"""Prepare the P3-021 RuntimeBoundary-only template delta from saved live metadata."""

import argparse
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    evidence, out = args.evidence.resolve(), args.output.resolve()
    if (
        not evidence.is_relative_to(ROOT / ".storage")
        or not out.is_relative_to(ROOT / ".storage")
        or out.exists()
    ):
        raise SystemExit("private_evidence_and_new_output_required")

    def read(name):
        return json.loads((evidence / (name + ".json")).read_text(encoding="utf-8"))

    original = read("security-foundation-template")["TemplateBody"]
    if isinstance(original, str):
        original = json.loads(original)
    state = read("security-foundation-state")
    if state["Status"] not in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}:
        raise SystemExit("foundation_not_complete")
    live = read("runtime-boundary-document")["PolicyVersion"]["Document"]
    candidate = copy.deepcopy(original)
    doc = candidate["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]

    def render(value):
        if isinstance(value, dict) and set(value) == {"Fn::Sub"}:
            text = value["Fn::Sub"]
            for key, replacement in {
                "AWS::AccountId": "089296488629",
                "AWS::Region": "us-east-1",
                "AWS::Partition": "aws",
            }.items():
                text = text.replace("${" + key + "}", replacement)
            if "${" in text:
                raise ValueError("unsupported_substitution")
            return text
        if isinstance(value, dict):
            return {key: render(item) for key, item in value.items()}
        if isinstance(value, list):
            return [render(item) for item in value]
        return value

    if render(doc) != live:
        raise SystemExit("live_boundary_template_mismatch_inspect")
    if any(s.get("Sid") == "VariantDeletes" for s in doc["Statement"]):
        raise SystemExit("variant_delete_already_present_inspect")
    statement = copy.deepcopy(next(s for s in doc["Statement"] if s.get("Sid") == "VariantWrites"))
    if statement["Action"] != ["s3:PutObject"]:
        raise SystemExit("unexpected_variant_scope")
    statement.update(Sid="VariantDeletes", Action=["s3:DeleteObject"])
    doc["Statement"].append(statement)
    restored = copy.deepcopy(candidate)
    restored["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]["Statement"].pop()
    if restored != original:
        raise SystemExit("unrelated_template_change")
    out.mkdir(parents=True)
    template = out / "foundation-runtime-boundary.template.json"
    template.write_text(json.dumps(candidate, separators=(",", ":")) + "\n", encoding="utf-8")
    if template.stat().st_size > 51_200:
        raise SystemExit("template_requires_reviewed_asset_publication")
    (out / "foundation-use-previous-parameters.json").write_text(
        json.dumps(
            [
                {"ParameterKey": item["ParameterKey"], "UsePreviousValue": True}
                for item in state["Parameters"]
            ],
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest = {
        "decision": "PREPARED_NOT_APPROVED_NOT_SUBMITTED",
        "stack_id": state["StackId"],
        "existing_role_arn": state.get("RoleARN"),
        "current_policy_version": read("runtime-boundary")["Policy"]["DefaultVersionId"],
        "only_changed_logical_id": "RuntimeBoundary",
        "only_added_statement": render(statement),
        "all_other_template_content_unchanged": True,
        "files_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())
        },
        "aws_mutations": False,
    }
    path = out / "boundary-manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "boundary_prepared": True,
                "only_changed_logical_id": "RuntimeBoundary",
                "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "aws_mutations": False,
            }
        )
    )


if __name__ == "__main__":
    main()
