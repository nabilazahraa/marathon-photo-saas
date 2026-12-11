"""P6-002 deploy pipeline tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import deploy
import test_api_release as fakes  # P5-010 fakes (sys.path set by deploy)

OLD, NEW = fakes.OLD, fakes.NEW
LIVE = "a" * 40
SOURCE = "b" * 40
WEB_OLD, WEB_NEW = "oldweb0001", "newweb0002"


class Session(fakes.FakeSession):
    def __init__(self) -> None:
        super().__init__(OLD)
        self.ecr.describe_images = self.describe_images  # type: ignore[attr-defined]
        self.image_tags = {OLD: ["p4-009-api-aaaaaaa"]}

    def describe_images(self, imageIds: list[dict[str, str]], **kwargs: Any) -> dict[str, Any]:
        digest = imageIds[0]["imageDigest"]
        return {"imageDetails": [{"imageTags": self.image_tags.get(digest, [])}]}


class Git:
    """Stands in for the repository: LIVE and SOURCE on main, LIVE before SOURCE."""

    def __init__(self, api: bool = True, migrations: bool = False) -> None:
        self.api, self.migrations = api, migrations
        self.main = {LIVE, SOURCE}

    def patches(self) -> list[Any]:
        return [
            mock.patch.object(deploy, "on_main", lambda sha: sha in self.main),
            mock.patch.object(
                deploy, "resolve", lambda prefix: LIVE if LIVE.startswith(prefix) else None
            ),
            mock.patch.object(deploy, "is_ancestor", lambda old, new: (old, new) == (LIVE, SOURCE)),
            mock.patch.object(deploy, "changed", self.changed),
        ]

    def changed(self, old: str, new: str, paths: tuple[str, ...]) -> bool:
        return self.migrations if paths == deploy.MIGRATION_INPUTS else self.api


class Web:
    def __init__(self) -> None:
        self.route = WEB_OLD
        self.published: list[str] = []
        self.routed: list[str] = []
        self.publish_fails = False

    def gen3(self, session: Any, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action == "list-aliases":
            routing = [{"DeploymentId": self.route, "Weight": 100}]
            return {"Aliases": [{"Type": "ENVIRONMENT", "RoutingConfig": routing}]}
        if action == "update-alias-routing":
            self.route = payload["RoutingConfig"][0]["DeploymentId"]
            self.routed.append(self.route)
            return {}
        raise AssertionError(action)

    def publish(self, session: Any, artifacts: Path, source_sha: str) -> str:
        if self.publish_fails:
            raise ValueError("web_deployment_failed")
        self.route = WEB_NEW
        self.published.append(source_sha)
        return WEB_NEW


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.git = Git()
        self.web = Web()
        self.health: list[bool] = []
        patches = [
            *self.git.patches(),
            mock.patch.object(deploy, "gen3", self.web.gen3),
            mock.patch.object(deploy, "publish_web", self.web.publish),
            mock.patch.object(deploy, "healthy", self.healthy),
            mock.patch.object(deploy.time, "sleep", lambda s: None),
            mock.patch.dict(deploy.os.environ, {"GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1"}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def healthy(self, attempts: int = 6, pause: float = 15) -> bool:
        return self.health.pop(0) if self.health else True


class Plan(Base):
    def test_reports_live_source_and_api_change(self) -> None:
        result = deploy.plan(Session(), None, SOURCE, False)
        self.assertEqual(
            result, {"liveApiSource": LIVE, "liveImageDigest": OLD, "apiChanged": True}
        )
        self.git.api = False
        self.assertFalse(deploy.plan(Session(), None, SOURCE, False)["apiChanged"])

    def test_refusals(self) -> None:
        self.git.main.discard(SOURCE)
        with self.assertRaisesRegex(ValueError, "^source_not_on_main$"):
            deploy.plan(Session(), None, SOURCE, False)
        self.git.main.add(SOURCE)
        self.git.migrations = True
        with self.assertRaisesRegex(ValueError, "^migration_pending_attended_step$"):
            deploy.plan(Session(), None, SOURCE, False)
        self.git.migrations = False
        session = Session()
        session.image_tags[OLD] = ["p5-007-download-aaaaaaa", "latest"]
        with self.assertRaisesRegex(ValueError, "^live_api_source_unknown$"):
            deploy.plan(session, None, SOURCE, False)

    def test_older_commit_needs_allow_older_and_still_no_migration_change(self) -> None:
        older = "c" * 40
        self.git.main.add(older)
        with self.assertRaisesRegex(ValueError, "^older_than_live_use_allow_older$"):
            deploy.plan(Session(), None, older, False)
        self.assertTrue(deploy.plan(Session(), None, older, True)["apiChanged"])
        self.git.migrations = True
        with self.assertRaisesRegex(ValueError, "^migration_pending_attended_step$"):
            deploy.plan(Session(), None, older, True)

    def test_image_tags_name_their_commit(self) -> None:
        for tag, commit in (
            ("p4-009-api-c324380", "c324380"),
            ("p5-010-api-e037960", "e037960"),
            (f"deploy-api-{SOURCE}-48690-2", SOURCE),
        ):
            match = deploy.IMAGE_TAG.fullmatch(tag)
            self.assertIsNotNone(match, tag)
            assert match is not None
            self.assertEqual(match.group(1), commit)
        for tag in ("p5-007-download-58f81d7", "latest", "api-xyz1234"):
            self.assertIsNone(deploy.IMAGE_TAG.fullmatch(tag), tag)


class UpdateImage(Base):
    def published(self) -> Session:
        session = Session()
        session.ecr.digests.add(NEW)
        return session

    def test_moves_only_the_image_with_a_deploy_change_set(self) -> None:
        session = self.published()
        result = deploy.update_image(session, None, "api", OLD, NEW, "DEPLOY-RUN-123-1")
        request = session.cf.requests[-1]
        self.assertRegex(request["ChangeSetName"], r"^deploy-api-[0-9a-f]{8}$")
        self.assertTrue(request["UsePreviousTemplate"])
        self.assertEqual(request["RoleARN"], fakes.BASE["stacks"]["HostedRuntime"]["roleArn"])
        changed = [p for p in request["Parameters"] if not p.get("UsePreviousValue")]
        self.assertEqual(changed, [{"ParameterKey": "Phase4ApiImageDigest", "ParameterValue": NEW}])
        self.assertEqual(result["imageDigest"], NEW)
        self.assertEqual(session.ecs.image, NEW)

    def test_refuses_unexpected_state(self) -> None:
        session = self.published()
        with self.assertRaisesRegex(ValueError, "^api_not_on_source$"):
            deploy.update_image(session, None, "api", NEW, OLD, "R")
        session.cf.change_entries["ApiRole"] = ("Modify", "False")
        with self.assertRaisesRegex(ValueError, "^change_set_not_as_expected$"):
            deploy.update_image(session, None, "api", OLD, NEW, "R")
        self.assertEqual(session.cf.executed, [])
        session = Session()
        with self.assertRaisesRegex(ValueError, "^target_image_not_in_registry$"):
            deploy.update_image(session, None, "api", OLD, NEW, "R")
        with self.assertRaisesRegex(ValueError, "^change_kind$"):
            deploy.update_image(self.published(), None, "other", OLD, NEW, "R")

    def test_parameter_drift_in_the_change_set_is_refused(self) -> None:
        session = self.published()
        key = next(
            k
            for k, v in session.cf.definitions.items()
            if not v.get("NoEcho") and k not in {"Phase4ApiImageDigest", "Phase4ActivateApi"}
        )
        session.cf.change_parameter_override = {key: "changed"}
        with self.assertRaisesRegex(ValueError, "^change_set_parameter_value$"):
            deploy.update_image(session, None, "api", OLD, NEW, "R")
        self.assertEqual(session.cf.executed, [])


class Run(Base):
    def go(self, session: Session) -> dict[str, Any]:
        with mock.patch.object(deploy, "publish_image", lambda *a: NEW):
            session.ecr.digests.add(NEW)
            out = io.StringIO()
            with redirect_stdout(out):
                try:
                    return deploy.run(session, None, SOURCE, Path("a"), Path("w"), False)
                except SystemExit as stop:
                    self.assertEqual(stop.code, 1)
                    result: dict[str, Any] = json.loads(out.getvalue())
                    return result

    def test_deploys_api_then_web(self) -> None:
        session = Session()
        result = self.go(session)
        self.assertTrue(result["completed"])
        self.assertEqual(session.ecs.image, NEW)
        self.assertEqual(self.web.route, WEB_NEW)
        self.assertEqual(result["previousWebDeployment"], WEB_OLD)

    def test_unchanged_api_deploys_only_the_web(self) -> None:
        self.git.api = False
        session = Session()
        result = self.go(session)
        self.assertTrue(result["completed"])
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.route, WEB_NEW)

    def test_failed_health_after_web_rolls_both_back(self) -> None:
        self.health = [True, False]
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "health_failed_after_web")
        self.assertEqual(result["rolledBack"]["web"], "restored")
        self.assertEqual(result["rolledBack"]["api"], "restored")
        self.assertEqual(self.web.route, WEB_OLD)
        self.assertEqual(session.ecs.image, OLD)
        self.assertRegex(session.cf.executed[-1], r"^deploy-rollback-[0-9a-f]{8}$")

    def test_failed_health_after_api_rolls_back_the_api_only(self) -> None:
        self.health = [False]
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "health_failed_after_api")
        self.assertNotIn("web", result["rolledBack"])
        self.assertEqual(self.web.published, [])
        self.assertEqual(session.ecs.image, OLD)

    def test_failed_web_publish_restores_the_api_and_leaves_the_alias(self) -> None:
        self.web.publish_fails = True
        session = Session()
        result = self.go(session)
        self.assertEqual(result["failed"], "web_deployment_failed")
        self.assertEqual(self.web.routed, [])
        self.assertEqual(session.ecs.image, OLD)

    def test_a_failed_plan_changes_nothing(self) -> None:
        self.git.migrations = True
        session = Session()
        with self.assertRaisesRegex(ValueError, "^migration_pending_attended_step$"):
            deploy.run(session, None, SOURCE, Path("a"), Path("w"), False)
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.published, [])


class Guards(unittest.TestCase):
    def test_only_the_github_deploy_role(self) -> None:
        ok = "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDev-GitHubDeploy/GitHubActions"
        self.assertTrue(deploy.ROLE_SESSION.fullmatch(ok))
        for arn in (
            "arn:aws:iam::089296488629:user/nabila-admin",
            "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDevDeploymentOperator/x",
            "arn:aws:sts::111111111111:assumed-role/MarathonPhotoDev-GitHubDeploy/x",
        ):
            self.assertIsNone(deploy.ROLE_SESSION.fullmatch(arn), arn)

    def test_run_reference_needs_numeric_run_ids(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"GITHUB_RUN_ID": "12", "GITHUB_RUN_ATTEMPT": "x"}):
            with self.assertRaisesRegex(ValueError, "^run_id$"):
                deploy.run_reference()

    def test_labels_never_carry_messages(self) -> None:
        self.assertEqual(deploy.label(ValueError("fixed_label")), "fixed_label")
        self.assertEqual(deploy.label(ValueError("has a secret value")), "ValueError")
        self.assertEqual(deploy.label(RuntimeError("x")), "RuntimeError")
        error = Exception("message")
        error.response = {"Error": {"Code": "AccessDenied", "Message": "arn..."}}  # type: ignore[attr-defined]
        self.assertEqual(deploy.label(error), "aws:AccessDenied")

    def test_api_inputs_cover_migrations(self) -> None:
        for path in deploy.MIGRATION_INPUTS:
            self.assertIn(path, deploy.API_INPUTS)


if __name__ == "__main__":
    unittest.main()
