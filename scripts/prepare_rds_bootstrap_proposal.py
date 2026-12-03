"""Render the six explicit historical guard changes for review; never apply them.

Only --output receives files. Frozen baseline/SQL suites and real migration
sources remain untouched. Tests replay the candidate in a disposable release.
"""

import argparse
import difflib
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    "0008_mutation_identity_guard.sql": "marathon_mutation_guard",
    "0010_worker_event_controls.sql": "marathon_event_controls",
    "0011_photo_validation.sql": "marathon_validation_authority",
    "0012_bib_matching.sql": "marathon_bib_matching",
    "0013_upload_cleanup.sql": "marathon_upload_cleanup",
    "0014_admin_failed_jobs.sql": "marathon_failed_job_resolver",
}


def proposed_sql(source: str, role: str) -> str:
    pattern = (
        r"OR EXISTS\s*\(SELECT FROM pg_auth_members WHERE\s*"
        rf"(?:roleid|member)='{role}'::regrole\s+OR\s+"
        rf"(?:roleid|member)='{role}'::regrole\)"
    )
    # Only the short-lived, verified administrative replay session can hold
    # creator/self grants. It is dropped before runtime verification. No guard
    # exception for runtime users, persistent operators or authority-as-member.
    replacement = f"""OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='{role}'::regrole OR
      (m.roleid='{role}'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))"""
    result, count = re.subn(pattern, replacement, source)
    if count != 1:
        raise ValueError("historical_guard_shape_changed")
    return result


def prepare(output: Path) -> dict[str, dict[str, str]]:
    output.mkdir(parents=True, exist_ok=False)
    changes = {}
    patch = []
    for name, role in ROLES.items():
        relative = "db/migrations/" + name
        before = subprocess.check_output(
            ["git", "show", "d4f65746f721f2bff02fda42c5b36d48d31a56b1:" + relative], cwd=ROOT
        )
        before_text = before.decode("utf-8")
        # Source SQL is pinned to LF by .gitattributes.
        after = proposed_sql(before_text, role).encode("utf-8")
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(after)
        changes[relative] = {
            "before_sha256": hashlib.sha256(before).hexdigest(),
            "candidate_sha256": hashlib.sha256(after).hexdigest(),
            "before_lf_sha256": hashlib.sha256(before.replace(b"\r\n", b"\n")).hexdigest(),
            "candidate_lf_sha256": hashlib.sha256(after.replace(b"\r\n", b"\n")).hexdigest(),
        }
        patch.extend(
            difflib.unified_diff(
                before_text.splitlines(keepends=True),
                after.decode().splitlines(keepends=True),
                fromfile="a/" + relative,
                tofile="b/" + relative,
            )
        )
    (output / "guard-changes.patch").write_text("".join(patch), "utf-8", newline="\n")
    (output / "guard-hashes.json").write_text(json.dumps(changes, indent=2) + "\n", "utf-8")
    return changes


def disposable_release(output: Path) -> Path:
    """Test-only copy: explicit candidate files never replace project sources."""
    candidate = output / "candidate"
    prepare(candidate)
    release = output / "release"
    shutil.copytree(ROOT / "db/migrations", release / "db/migrations")
    shutil.copytree(ROOT / "docs/database", release / "docs/database")
    shutil.copy2(ROOT / "alembic.ini", release / "alembic.ini")
    for relative in json.loads((candidate / "guard-hashes.json").read_text()):
        shutil.copyfile(candidate / relative, release / relative)
    target = release / "docs/exec-plans"
    target.mkdir(parents=True)
    shutil.copyfile(candidate / "guard-hashes.json", target / "p3-rds-bootstrap-guard-hashes.json")
    return release


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    prepare(arguments.output)
    print("historical_guard_proposal_rendered_not_applied")
