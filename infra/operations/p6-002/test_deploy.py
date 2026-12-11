"""P6-002 deploy pipeline tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import deploy
import test_api_release as fakes  # P5-010 fakes (sys.path set by deploy)

OLD, NEW = fakes.OLD, fakes.NEW
LIVE = "a" * 40
SOURCE = "b" * 40
WEB_OLD, WEB_NEW = "oldweb0001", "newweb0002"
REAL_PUBLISH_WEB = deploy.publish_web


def expires_in(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()


class Session(fakes.FakeSession):
    def __init__(self) -> None:
        super().__init__(OLD)
        self.ecr.describe_images = self.describe_images  # type: ignore[attr-defined]
        self.cf.delete_change_set = self.delete_change_set  # type: ignore[attr-defined]
        self.image_tags = {OLD: ["p4-009-api-aaaaaaa"]}
        self.deleted: list[str] = []

    def describe_images(self, imageIds: list[dict[str, str]], **kwargs: Any) -> dict[str, Any]:
        digest = imageIds[0]["imageDigest"]
        return {"imageDetails": [{"imageTags": self.image_tags.get(digest, [])}]}

    def delete_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.deleted.append(ChangeSetName)


class Git:
    """Stands in for the repository: LIVE and SOURCE on main, SOURCE the tip, LIVE before it."""

    def __init__(self) -> None:
        self.api, self.migrations = True, False
        self.main = {LIVE, SOURCE}
        self.tip = SOURCE

    def patches(self) -> list[Any]:
        return [
            mock.patch.object(deploy, "on_main", lambda sha: sha in self.main),
            mock.patch.object(deploy, "resolve", self.resolve),
            mock.patch.object(deploy, "is_ancestor", lambda old, new: (old, new) == (LIVE, SOURCE)),
            mock.patch.object(deploy, "changed", self.changed),
        ]

    def resolve(self, prefix: str) -> str | None:
        if prefix == deploy.MAIN:
            return self.tip
        return LIVE if LIVE.startswith(prefix) else None

    def changed(self, old: str, new: str, paths: tuple[str, ...]) -> bool:
        return self.migrations if paths == deploy.MIGRATION_INPUTS else self.api


class Web:
    def __init__(self) -> None:
        self.route = WEB_OLD
        self.published: list[str] = []
        self.routed: list[str] = []
        self.publish_fails = False
        self.statuses: list[str] = []  # get-deployment answers, then SUCCEEDED
        self.source_type = "PREBUILT_ARTIFACT"

    def gen3(self, session: Any, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action == "list-aliases":
            routing = [{"DeploymentId": self.route, "Weight": 100}]
            return {"Aliases": [{"Type": "ENVIRONMENT", "RoutingConfig": routing}]}
        if action == "update-alias-routing":
            self.route = payload["RoutingConfig"][0]["DeploymentId"]
            self.routed.append(self.route)
            return {}
        if action == "get-deployment":
            status = self.statuses.pop(0) if self.statuses else "SUCCEEDED"
            if status == "SUCCEEDED":
                self.route = payload["DeploymentId"]  # Amplify routes on success
            source = {"ManualUploadSource": {"SourceType": self.source_type}}
            return {"Status": status, "SourceConfig": source}
        raise AssertionError(action)

    def publish(self, session: Any, artifacts: Path, source_sha: str, state: Any) -> str:
        if self.publish_fails:
            raise ValueError("web_deployment_failed")
        state["webDeployment"] = WEB_NEW
        self.published.append(source_sha)
        self.route = WEB_NEW
        return WEB_NEW


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.git = Git()
        self.web = Web()
        self.health: list[bool] = []
        self.health_urls: list[tuple[str, ...]] = []
        environment = {
            "GITHUB_RUN_ID": "123",
            "GITHUB_RUN_ATTEMPT": "1",
            "DEPLOY_CREDENTIALS_EXPIRE": expires_in(7100),
        }
        patches = [
            *self.git.patches(),
            mock.patch.object(deploy, "gen3", self.web.gen3),
            mock.patch.object(deploy, "publish_web", self.web.publish),
            mock.patch.object(deploy, "healthy", self.healthy),
            mock.patch.object(deploy.time, "sleep", lambda s: None),
            mock.patch.dict(deploy.os.environ, environment),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def healthy(self, attempts: int = 6, pause: float = 15, urls: Any = deploy.HEALTH) -> bool:
        self.health_urls.append(urls)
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

    def test_live_source_must_be_a_main_commit(self) -> None:
        self.git.main.discard(LIVE)
        with self.assertRaisesRegex(ValueError, "^live_api_source_unknown$"):
            deploy.plan(Session(), None, SOURCE, False)

    def test_only_the_newest_main_commit_without_allow_older(self) -> None:
        newer = "d" * 40
        self.git.main.add(newer)
        self.git.tip = newer
        with self.assertRaisesRegex(ValueError, "^not_newest_main_use_allow_older$"):
            deploy.plan(Session(), None, SOURCE, False)
        self.assertTrue(deploy.plan(Session(), None, SOURCE, True)["apiChanged"])

    def test_older_than_live_needs_allow_older_and_still_no_migration_change(self) -> None:
        older = "c" * 40
        self.git.main.add(older)
        self.git.tip = older  # even as the tip, it is older than the running API
        with self.assertRaisesRegex(ValueError, "^older_than_live_use_allow_older$"):
            deploy.plan(Session(), None, older, False)
        self.assertTrue(deploy.plan(Session(), None, older, True)["apiChanged"])
        self.git.migrations = True
        with self.assertRaisesRegex(ValueError, "^migration_pending_attended_step$"):
            deploy.plan(Session(), None, older, True)

    def test_stack_state(self) -> None:
        session = Session()
        session.cf.status = "UPDATE_ROLLBACK_COMPLETE"  # back on its template after a failure
        self.assertEqual(deploy.plan(session, None, SOURCE, False)["liveImageDigest"], OLD)
        session.cf.status = "UPDATE_IN_PROGRESS"
        with self.assertRaisesRegex(ValueError, "^stack_not_stable$"):
            deploy.plan(session, None, SOURCE, False)
        session = Session()
        session.cf.templates["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^base_template_application$"):
            deploy.plan(session, None, SOURCE, False)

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
        state: dict[str, Any] = {}
        result = deploy.update_image(session, None, "api", OLD, NEW, "DEPLOY-RUN-123-1", state)
        request = session.cf.requests[-1]
        self.assertRegex(request["ChangeSetName"], r"^deploy-api-[0-9a-f]{8}$")
        self.assertTrue(request["UsePreviousTemplate"])
        self.assertEqual(request["RoleARN"], fakes.BASE["stacks"]["HostedRuntime"]["roleArn"])
        changed = [p for p in request["Parameters"] if not p.get("UsePreviousValue")]
        self.assertEqual(changed, [{"ParameterKey": "Phase4ApiImageDigest", "ParameterValue": NEW}])
        self.assertEqual(result["imageDigest"], NEW)
        self.assertEqual(session.ecs.image, NEW)
        self.assertTrue(state["apiExecuted"])

    def refused(self, session: Session, label: str, kind: str = "api") -> None:
        state: dict[str, Any] = {}
        with self.assertRaisesRegex(ValueError, f"^{label}$"):
            deploy.update_image(session, None, kind, OLD, NEW, "R", state)
        self.assertEqual(session.cf.executed, [])
        self.assertNotIn("apiExecuted", state)

    def test_refused_change_sets_are_deleted_and_move_nothing(self) -> None:
        session = self.published()
        session.cf.change_entries["ApiRole"] = ("Modify", "False")
        self.refused(session, "change_set_not_as_expected")
        self.assertEqual(len(session.deleted), 1)
        session = self.published()
        session.cf.change_template = {"Resources": {}}
        self.refused(session, "change_set_template")
        session = self.published()
        session.cf.change_parameter_override = {"Phase4ApiImageDigest": OLD}
        self.refused(session, "change_set_image")
        session = self.published()
        session.cf.change_status = "FAILED"
        self.refused(session, "change_set_failed")
        session = self.published()
        session.cf.execution_status = "UNAVAILABLE"
        self.refused(session, "change_set_not_executable")
        session = self.published()
        session.cf.change_drop_parameter = "Phase4ActivateApi"
        self.refused(session, "change_set_parameters")

    def test_parameter_drift_in_the_change_set_is_refused(self) -> None:
        session = self.published()
        key = next(
            k
            for k, v in session.cf.definitions.items()
            if not v.get("NoEcho") and k not in {"Phase4ApiImageDigest", "Phase4ActivateApi"}
        )
        session.cf.change_parameter_override = {key: "changed"}
        self.refused(session, "change_set_parameter_value")

    def test_preconditions(self) -> None:
        session = self.published()
        with self.assertRaisesRegex(ValueError, "^api_not_on_source$"):
            deploy.update_image(session, None, "api", NEW, OLD, "R")
        self.refused(Session(), "target_image_not_in_registry")
        session = self.published()
        session.cf.values["Phase4ActivateApi"] = "false"
        self.refused(session, "api_not_active")
        with self.assertRaisesRegex(ValueError, "^change_kind$"):
            deploy.update_image(self.published(), None, "other", OLD, NEW, "R")

    def test_a_crashing_api_still_rolls_back(self) -> None:
        session = self.published()
        session.ecs.running = 0  # not steady
        self.refused(session, "api_not_steady")

        def recover(image: str) -> None:
            session.ecs.move_to(image)
            session.ecs.running = 1

        session.cf.on_execute = recover
        state: dict[str, Any] = {}
        deploy.update_image(session, None, "rollback", OLD, NEW, "R", state)
        self.assertRegex(session.cf.executed[-1], r"^deploy-rollback-[0-9a-f]{8}$")

    def test_failed_stack_update_is_reported(self) -> None:
        session = self.published()

        def fail(image: str) -> None:
            session.cf.status = "UPDATE_ROLLBACK_COMPLETE"

        session.cf.on_execute = fail
        with self.assertRaisesRegex(ValueError, "^stack_update_failed$"):
            deploy.update_image(session, None, "api", OLD, NEW, "R")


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
        # After the API only the API endpoints count; a broken website cannot block a fix.
        self.assertEqual(self.health_urls[0], deploy.API_HEALTH)
        self.assertEqual(self.health_urls[1], deploy.HEALTH)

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
        self.assertNotIn("web", result["rolledBack"])
        self.assertEqual(session.ecs.image, OLD)

    def test_web_rollback_waits_for_a_late_deployment_before_routing_back(self) -> None:
        # The new deployment is still running when health fails; Amplify would route the
        # alias to it when it finishes, so the rollback waits for it first.
        self.health = [True, False]
        self.web.route = WEB_OLD

        def publish(session: Any, artifacts: Path, source_sha: str, state: Any) -> str:
            state["webDeployment"] = WEB_NEW
            self.web.statuses = ["IN_PROGRESS", "IN_PROGRESS", "SUCCEEDED"]
            return WEB_NEW

        with mock.patch.object(deploy, "publish_web", publish):
            result = self.go(Session())
        self.assertEqual(result["rolledBack"]["web"], "restored")
        self.assertEqual(self.web.statuses, [])
        self.assertEqual(self.web.route, WEB_OLD)

    def test_refused_api_change_reports_nothing_moved(self) -> None:
        session = Session()
        session.cf.change_entries["ApiRole"] = ("Modify", "False")
        result = self.go(session)
        self.assertEqual(result["failed"], "change_set_not_as_expected")
        self.assertNotIn("api", result["rolledBack"])
        self.assertEqual(session.cf.executed, [])

    def test_too_little_session_time_changes_nothing(self) -> None:
        session = Session()
        with mock.patch.dict(deploy.os.environ, {"DEPLOY_CREDENTIALS_EXPIRE": expires_in(1800)}):
            result = self.go(session)
        self.assertEqual(result["failed"], "too_little_session_time_for_api")
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.published, [])

    def test_a_failed_plan_changes_nothing(self) -> None:
        self.git.migrations = True
        session = Session()
        with self.assertRaisesRegex(ValueError, "^migration_pending_attended_step$"):
            deploy.run(session, None, SOURCE, Path("a"), Path("w"), False)
        self.assertEqual(session.cf.executed, [])
        self.assertEqual(self.web.published, [])


class WebChecks(Base):
    def test_wait_web_requires_a_prebuilt_artifact(self) -> None:
        self.web.source_type = "REPOSITORY"
        with self.assertRaisesRegex(ValueError, "^web_source_type$"):
            deploy.wait_web(None, WEB_NEW)
        self.web.source_type = "PREBUILT_ARTIFACT"
        self.web.statuses = ["FAILED"]
        with self.assertRaisesRegex(ValueError, "^web_deployment_failed$"):
            deploy.wait_web(None, WEB_NEW)

    def test_publish_verifies_the_sealed_build(self) -> None:
        verify = mock.Mock(side_effect=ValueError("frontend_manifest_binding"))
        with (
            mock.patch.object(deploy.frontend_release, "verify", verify),
            self.assertRaisesRegex(ValueError, "^frontend_manifest_binding$"),
        ):
            REAL_PUBLISH_WEB(None, Path("w"), SOURCE, {})


class Guards(unittest.TestCase):
    def test_only_the_github_deploy_role(self) -> None:
        ok = "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDev-GitHubDeploy/deploy-1-1"
        self.assertTrue(deploy.ROLE_SESSION.fullmatch(ok))
        for arn in (
            "arn:aws:iam::089296488629:user/nabila-admin",
            "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDevDeploymentOperator/x",
            "arn:aws:sts::111111111111:assumed-role/MarathonPhotoDev-GitHubDeploy/x",
        ):
            self.assertIsNone(deploy.ROLE_SESSION.fullmatch(arn), arn)

    def test_aws_binds_account_and_role(self) -> None:
        for identity, label in (
            ({"Account": "111111111111", "Arn": "x"}, "account_binding"),
            (
                {"Account": "089296488629", "Arn": "arn:aws:iam::089296488629:user/a"},
                "github_deploy_role_required",
            ),
        ):
            sts = mock.Mock()
            sts.client.return_value.get_caller_identity.return_value = identity
            with (
                mock.patch("boto3.Session", return_value=sts),
                self.assertRaisesRegex(ValueError, f"^{label}$"),
            ):
                deploy.aws()

    def test_publish_image_verifies_the_seal(self) -> None:
        with (
            mock.patch.object(
                deploy.api_artifacts, "verify", side_effect=ValueError("api_manifest_binding")
            ),
            self.assertRaisesRegex(ValueError, "^api_manifest_binding$"),
        ):
            deploy.publish_image(Session(), None, Path("a"), SOURCE)

    def test_run_reference_needs_numeric_run_ids(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"GITHUB_RUN_ID": "12", "GITHUB_RUN_ATTEMPT": "x"}):
            with self.assertRaisesRegex(ValueError, "^run_id$"):
                deploy.run_reference()

    def test_session_expiry_is_required(self) -> None:
        with mock.patch.dict(deploy.os.environ, {"DEPLOY_CREDENTIALS_EXPIRE": ""}):
            with self.assertRaisesRegex(ValueError, "^credential_expiry_unknown$"):
                deploy.seconds_left()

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

    def test_budgets_fit_the_two_hour_session(self) -> None:
        # The worst case after each step starts, including a full rollback, fits the budget.
        api_worst = 2 * deploy.CHANGE_SET_WAIT + 2 * deploy.STACK_WAIT + deploy.HEALTH_WAIT
        web_worst = (
            2 * deploy.WEB_WAIT
            + 4 * deploy.CHANGE_SET_WAIT
            + deploy.HEALTH_WAIT
            + deploy.STACK_WAIT
        )
        self.assertGreaterEqual(deploy.BEFORE_API, api_worst)
        self.assertGreaterEqual(deploy.BEFORE_WEB, web_worst)
        # Both fit in the 7200 s session after the job's setup steps.
        self.assertLess(max(deploy.BEFORE_API, deploy.BEFORE_WEB), 7200 - 900)
        self.assertGreaterEqual(deploy.HEALTH_WAIT, 6 * 3 * 20 + 5 * 15 - 60)


if __name__ == "__main__":
    unittest.main()
