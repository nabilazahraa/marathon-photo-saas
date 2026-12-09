"""Attended, single-challenge hosted smoke; private inputs/cookies remain in memory."""

from __future__ import annotations

import argparse
import copy
import getpass
import hmac
import http.cookiejar
import json
import re
import secrets
import urllib.error
import urllib.request
from pathlib import Path
from uuid import UUID, uuid4

from phase4_contract import ROOT, WEB, approval, require, safe_main, session
from phase4_deploy import PHASE4, health, journal, pipeline, save
from phase4_diagnostics import bind_failure_sink, diagnosed, set_stage
from phase4_forwarding import NoRedirect

REQUEST = "6010137d76f464a158b9cdc4360e96b3272e7cef24"
VERIFY = "601efac4e628cfc096eee5a430e923b7a9083395b5"
LOGOUT = "40ff7c86e05ae26fe6b89f3b9dd2a0e0e6882d6afe"
SESSION = "__Host-mp_participant"
CHALLENGE = "__Host-mp_participant_code"


def multipart(event, fields, boundary):
    items = [] if fields is None else [("_1_" + k, v) for k, v in fields.items()]
    items.append(
        ("0", json.dumps([event] if fields is None else [event, "$K1"], separators=(",", ":")))
    )
    return (
        "".join(
            "--"
            + boundary
            + '\r\nContent-Disposition: form-data; name="'
            + k
            + '"\r\n\r\n'
            + v
            + "\r\n"
            for k, v in items
        )
        + "--"
        + boundary
        + "--\r\n"
    ).encode()


@diagnosed("http.otp")
def response(jar, path, *, event=None, action=None, fields=None):
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPCookieProcessor(jar)
    )
    headers = {"Origin": WEB}
    data = None
    if action:
        boundary = "p6" + secrets.token_hex(12)
        headers.update(
            {
                "Next-Action": action,
                "Accept": "text/x-component",
                "Content-Type": "multipart/form-data; boundary=" + boundary,
            }
        )
        data = multipart(event, fields, boundary)
    request = urllib.request.Request(WEB + path, data=data, headers=headers)
    try:
        handle = opener.open(request, timeout=20)
    except urllib.error.HTTPError as error:
        handle = error
    with handle:
        handle.read(4096)  # Never retain/render/log response bodies.
        return handle.status, handle.headers.get(
            "x-action-redirect", handle.headers.get("Location", "")
        )


def cookie(jar, name):
    values = [c for c in jar if c.name == name]
    require(len(values) == 1, "expected_host_cookie")
    value = values[0]
    attributes = {k.lower(): str(v).lower() for k, v in value._rest.items()}
    require(
        value.secure
        and value.path == "/"
        and not value.domain_specified
        and "httponly" in attributes
        and attributes.get("samesite") == "strict",
        "host_cookie_security",
    )
    return value


def smoke(event, bib, recipient, *, before_request, code_input=getpass.getpass):
    jar = http.cookiejar.CookieJar()
    path = "/events/" + event + "/sign-in"
    before_request()  # Persist the one-request budget before any network send.
    status, target = response(
        jar, path, event=event, action=REQUEST, fields={"bibNumber": bib, "email": recipient}
    )
    require(status in {200, 303} and "step=code" in target, "otp_challenge_unavailable_no_retry")
    challenge = copy.copy(cookie(jar, CHALLENGE))
    code = code_input("Enter the received OTP privately: ").strip()
    require(re.fullmatch(r"[0-9]{6}", code), "otp_code_format")
    wrong = code[:-1] + str((int(code[-1]) + 1) % 10)
    _, target = response(jar, path, event=event, action=VERIFY, fields={"code": wrong})
    require(
        "error=refused" in target and not any(c.name == SESSION for c in jar),
        "wrong_code_not_refused",
    )
    _, target = response(jar, path, event=event, action=VERIFY, fields={"code": code})
    require("/events/" + event + "/me" in target, "otp_login_not_completed")
    active = copy.copy(cookie(jar, SESSION))
    require(
        response(jar, "/events/" + event + "/me")[0] == 200, "authenticated_gallery_unavailable"
    )
    require(
        response(jar, "/events/" + str(uuid4()) + "/me")[0] in {303, 307, 308, 401, 403, 404},
        "other_event_not_refused",
    )
    replay = http.cookiejar.CookieJar()
    replay.set_cookie(challenge)
    _, target = response(replay, path, event=event, action=VERIFY, fields={"code": code})
    require(
        ("error=refused" in target or "error=expired" in target)
        and not any(c.name == SESSION for c in replay),
        "otp_replay_not_refused",
    )
    response(jar, path, event=event, action=LOGOUT)
    stale = http.cookiejar.CookieJar()
    stale.set_cookie(active)
    require(
        response(stale, "/events/" + event + "/me")[0] in {303, 307, 308, 401, 403},
        "logout_session_not_revoked",
    )
    return {
        "singleChallengeRequested": True,
        "wrongCodeRefused": True,
        "loginAndGalleryPassed": True,
        "otherEventRefused": True,
        "replayRefused": True,
        "logoutRevoked": True,
        "secureCookiesVerified": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PHASE4 / "operation.json")
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument(
        "--state", type=Path, default=ROOT / "infra/.tools/phase4-execution-state.json"
    )
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    set_stage("otp")
    require(args.execute, "explicit_execution_required")
    manifest, digest, record = approval(args.manifest, args.approval)
    require(
        args.state.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_state_path"
    )
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    key = hmac.digest(password.encode(), b"P6_PHASE4_JOURNAL|" + digest.encode(), "sha256")
    state = journal(args.state, digest, key)
    from phase4_reconcile_r3 import require_reconciled

    require_reconciled(manifest, args.state, state, record)
    require(
        state["completed"][-1:] == ["activate"] and not state.get("otpChallengeRequested"),
        "one_challenge_budget_or_stage",
    )
    require(state.get("recoveryRestriction") != "rollback-only", "recovery_rollback_only")

    def diagnostic_sink(report):
        state["failure"] = report
        save(args.state, state, key)

    bind_failure_sink(diagnostic_sink)
    ses = read.client("sesv2", config=config)
    require(
        ses.get_configuration_set(ConfigurationSetName="marathon-photo-dev-login")[
            "SendingOptions"
        ]["SendingEnabled"]
        is True,
        "sending_not_active",
    )
    require(ses.get_account()["ProductionAccessEnabled"] is False, "approved_sandbox_mode_required")
    event = str(
        UUID(getpass.getpass("Existing published empty synthetic-test event UUID: ").strip())
    )
    bib = getpass.getpass("Fresh synthetic registration bib: ").strip()
    recipient = getpass.getpass("Previously verified recipient address (private): ").strip()
    require(
        1 <= len(bib) <= 64
        and len(recipient) <= 254
        and recipient.isascii()
        and re.fullmatch(r"[^@\s<>]+@[^@\s<>]+", recipient),
        "private_test_inputs",
    )
    require(
        ses.get_email_identity(EmailIdentity=recipient)["VerifiedForSendingStatus"] is True,
        "verified_test_recipient_required",
    )
    pipeline(read, config, manifest)
    health()

    def before():
        state["otpChallengeRequested"] = True
        save(args.state, state, key)

    evidence = smoke(event, bib, recipient, before_request=before)
    pipeline(read, config, manifest)
    health()
    state["otpFlowPassed"] = True
    state["otpEvidence"] = evidence
    save(args.state, state, key)
    print(
        json.dumps(
            {
                "hostedOtpFlowPassed": True,
                "syntheticRegistrationCleanupStillRequired": True,
                **evidence,
            }
        )
    )


if __name__ == "__main__":
    safe_main(main)
