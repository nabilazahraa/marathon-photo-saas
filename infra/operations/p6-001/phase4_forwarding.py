"""Bounded deployed Next server-action probe; all sensitive state stays in memory."""

from __future__ import annotations

import hmac
import ipaddress
import json
import secrets
import urllib.error
import urllib.request
from uuid import uuid4

from psycopg import sql

WEB = "https://marathon-photo-dev-web.amplify.app"
API = "https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com"
ACTION = "6010137d76f464a158b9cdc4360e96b3272e7cef24"
ROLE = "marathon_participant_rate_limiter"
SPOOFS = ("203.0.113.19", "198.51.100.23")


def require(value, label):
    if not value:
        raise ValueError(label)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http(url, data=None, headers=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with opener.open(request, timeout=15) as response:
            return response.status, response.read(4097), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(4097), error.headers


def multipart(event, email, boundary):
    # Exact encodeReply([event, FormData]) protocol of the pinned Next artifact.
    values = [
        ("_1_bibNumber", "P6-PROBE-NONEXISTENT"),
        ("_1_email", email),
        ("0", json.dumps([event, "$K1"], separators=(",", ":"))),
    ]
    body = "".join(
        "--"
        + boundary
        + '\r\nContent-Disposition: form-data; name="'
        + key
        + '"\r\n\r\n'
        + value
        + "\r\n"
        for key, value in values
    )
    return (body + "--" + boundary + "--\r\n").encode()


def source_key(rate_key, address):
    address = ipaddress.ip_address(address)
    normalized = (
        str(ipaddress.IPv6Network((address, 64), strict=False))
        if address.version == 6
        else str(address)
    )
    return hmac.digest(rate_key, b"request-source\0client:" + normalized.encode(), "sha256")


def as_counter(connection, callback, *, local_test=False):
    """No definer membership is ever committed; only fixed counter statements run."""
    require(
        connection.execute(
            (
                "SELECT pg_has_role(session_user,%s,'MEMBER WITH ADMIN OPTION'),N"
                "OT pg_has_role(session_user,%s,'SET'),NOT pg_has_role(session_us"
                "er,%s,'USAGE')"
            ),
            (ROLE, ROLE, ROLE),
        ).fetchone()
        == (True, True, True),
        "counter_authority_required",
    )
    before = connection.execute(
        (
            "SELECT roleid,member,grantor,admin_option,inherit_option,set_opt"
            "ion FROM pg_auth_members WHERE roleid=%s::regrole OR member=%s::"
            "regrole ORDER BY 1,2,3"
        ),
        (ROLE, ROLE),
    ).fetchall()
    require(
        not before
        or local_test
        and connection.info.host == "127.0.0.1"
        and connection.info.dbname.startswith("marathon_photo_test_")
        and len(before) == 1
        and before[0][3:] == (True, False, False),
        "unexpected_counter_membership",
    )
    with connection.transaction():
        connection.execute(
            sql.SQL(
                "GRANT {} TO marathon_bootstrap WITH ADMIN FALSE, INHERIT FALSE, SET TRUE"
            ).format(sql.Identifier(ROLE))
        )
        connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(ROLE)))
        result = callback()
        connection.execute("RESET ROLE")
        connection.execute(
            sql.SQL("REVOKE {} FROM marathon_bootstrap").format(sql.Identifier(ROLE))
        )
        require(
            connection.execute(
                "SELECT roleid,member,grantor,admin_option,inherit_option,set_option "
                "FROM pg_auth_members WHERE roleid=%s::regrole "
                "OR member=%s::regrole ORDER BY 1,2,3",
                (ROLE, ROLE),
            ).fetchall()
            == before,
            "counter_membership_cleanup",
        )
    return result


def probe(connection, rate_key, *, http_call=http, counter_context=as_counter):
    # One known independent client is sufficient to reject both a spoofed address
    # and a shared hosting-proxy address: expected keys bind the observed egress IP.
    status, data, _ = http_call("https://checkip.amazonaws.com/")
    require(status == 200 and len(data) < 80, "egress_probe_failed")
    address = ipaddress.ip_address(data.decode().strip())
    require(address.is_global, "public_probe_source_required")
    keys = [source_key(rate_key, str(address)), *(source_key(rate_key, v) for v in SPOOFS)]
    require(len(set(keys)) == 3, "probe_source_collision")
    # Every attempt gets distinct .invalid mail buckets and an absent event UUID.
    event, marker = str(uuid4()), secrets.token_hex(8)
    emails = [f"p6-{marker}-{n}@example.invalid" for n in range(2)]
    email_keys = [hmac.digest(rate_key, b"request-email\0" + e.encode(), "sha256") for e in emails]

    def snapshot():
        return dict(
            connection.execute(
                (
                    "SELECT bucket_key,hits FROM marathon.participant_auth_rate_limit"
                    "s WHERE bucket_key=ANY(%s) AND window_start=to_timestamp(floor(e"
                    "xtract(epoch FROM clock_timestamp())/3600)*3600)"
                ),
                (keys,),
            ).fetchall()
        )

    require(
        connection.execute(
            "SELECT extract(epoch FROM clock_timestamp())::bigint % 3600 < 3480"
        ).fetchone()
        == (True,),
        "probe_hour_boundary",
    )
    before = counter_context(connection, snapshot)
    try:
        for index, email in enumerate(emails):
            boundary = "p6" + secrets.token_hex(12)
            headers = {
                "Origin": WEB,
                "Next-Action": ACTION,
                "Accept": "text/x-component",
                "Content-Type": "multipart/form-data; boundary=" + boundary,
            }
            if index:
                headers.update(
                    {
                        "X-Forwarded-For": ", ".join(SPOOFS),
                        "X-Marathon-Client-Source": SPOOFS[0],
                        "X-Marathon-Proxy-Secret": "p6-invalid-proxy-" + marker,
                    }
                )
            status, _, response_headers = http_call(
                WEB + "/events/" + event + "/sign-in", multipart(event, email, boundary), headers
            )
            require(
                status in {200, 303}
                and "step=code"
                in response_headers.get("x-action-redirect", response_headers.get("Location", "")),
                "server_action_probe_failed",
            )
        after = counter_context(connection, snapshot)
        require(after.get(keys[0], 0) - before.get(keys[0], 0) == 2, "forwarded_source_unproven")
        require(
            all(after.get(k, 0) == before.get(k, 0) for k in keys[1:]), "forwarding_spoof_accepted"
        )
        # Direct API requests must not trust client-controlled proxy/source fields.
        control_email = f"p6-{marker}-direct@example.invalid"
        email_keys.append(
            hmac.digest(rate_key, b"request-email\0" + control_email.encode(), "sha256")
        )
        body = json.dumps(
            {
                "eventId": event,
                "bibNumber": "P6-PROBE-NONEXISTENT",
                "registeredEmail": control_email,
            }
        ).encode()
        status, _, _ = http_call(
            API + "/v1/participant/auth/challenges",
            body,
            {
                "Origin": WEB,
                "Content-Type": "application/json",
                "X-Marathon-Client-Source": SPOOFS[0],
                "X-Marathon-Proxy-Secret": "p6-invalid-proxy-" + marker,
            },
        )
        require(status == 202, "direct_proxy_probe_failed")
        end = counter_context(connection, snapshot)
        require(all(end.get(k, 0) == after.get(k, 0) for k in keys), "direct_proxy_spoof_accepted")
    finally:
        # Only nonce-specific synthetic email counters are removed. Never subtract
        # or delete shared source counters; their normal retention remains intact.
        counter_context(
            connection,
            lambda: connection.execute(
                "DELETE FROM marathon.participant_auth_rate_limits WHERE bucket_key=ANY(%s)",
                (email_keys,),
            ),
        )
    return {
        "forwardedSourceVerified": True,
        "spoofResistanceVerified": True,
        "syntheticEmailCountersRemoved": True,
    }
