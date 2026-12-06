"""SELECT-only exact restored-database authority probe in existing private ECS."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import math
import os
import re
import time
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

ACCOUNT = "089296488629"
REGION = "us-east-1"
TARGET = "marathonphotodev-restore-20261206"
ARN = f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{TARGET}"
RESOURCE = "db-RHSZMWY5JQCG4G6ZWBAJOWNDHA"
HOST = TARGET + ".cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
SNAPSHOT = (
    f"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08"
)
KEY = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
OWNER = "marathon_platform_admin_resolver"
AAD = f"P3_RESTORE_AUTHORITY_PROBE_V1|{ACCOUNT}|{REGION}|{ARN}|{RESOURCE}|{HOST}".encode()


class ProbeError(Exception):
    """Only fixed source-defined diagnostic labels."""


def require(value: object, label: str) -> None:
    if not value:
        raise ProbeError(label)


def validate_request(payload: dict[str, Any], source: bytes, now: float) -> None:
    expected = {
        "operation": "read_only_restore_authority_probe_v1",
        "account": ACCOUNT,
        "region": REGION,
        "target_arn": ARN,
        "resource_id": RESOURCE,
        "endpoint": HOST,
        "snapshot_arn": SNAPSHOT,
        "approval_scope": "restore_select_only_authority_probe",
        "source_sha256": hashlib.sha256(source).hexdigest(),
    }
    fields = set(expected) | {
        "approval_reference",
        "operator_arn",
        "expires_at",
        "not_before",
        "restore_receipt_sha256",
        "bootstrap_secret_arn",
        "target_metadata",
    }
    require(set(payload) == fields, "request_fields")
    require(all(payload.get(name) == value for name, value in expected.items()), "request_binding")
    require(
        isinstance(payload["approval_reference"], str)
        and re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", payload["approval_reference"])
        and not payload["approval_reference"].startswith("PENDING"),
        "approval_reference",
    )
    require(
        isinstance(payload["operator_arn"], str)
        and re.fullmatch(
            rf"arn:aws:(?:iam|sts)::{ACCOUNT}:[A-Za-z0-9+=,.@_/-]+", payload["operator_arn"]
        ),
        "operator_binding",
    )
    require(
        isinstance(payload["restore_receipt_sha256"], str)
        and re.fullmatch(r"[0-9a-f]{64}", payload["restore_receipt_sha256"]),
        "restore_receipt_binding",
    )
    require(
        isinstance(payload["bootstrap_secret_arn"], str)
        and payload["bootstrap_secret_arn"].startswith(
            f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:"
        ),
        "bootstrap_secret_binding",
    )
    start, expiry = payload["not_before"], payload["expires_at"]
    require(
        type(start) in (int, float)
        and type(expiry) in (int, float)
        and math.isfinite(start)
        and math.isfinite(expiry)
        and now - 3600 <= start <= now + 30
        and now <= expiry <= now + 3600
        and 0 < expiry - start <= 3600,
        "request_freshness",
    )
    metadata = payload["target_metadata"]
    expected_metadata = {
        "status": "available",
        "engine": "postgres",
        "engine_version": "17.11",
        "publicly_accessible": False,
        "storage_encrypted": True,
        "kms_key_arn": KEY,
        "deletion_protection": True,
        "subnet_group": "marathonphotodev-subnets-v1",
        "security_group_ids": ["sg-06289334fd0b60523"],
        "parameter_group": "marathonphotodev-postgres17-v1",
        "parameter_apply_status": "in-sync",
    }
    require(isinstance(metadata, dict), "target_metadata")
    require(set(metadata) == set(expected_metadata) | {"verified_at"}, "target_metadata_fields")
    require(
        all(
            type(metadata[name]) is type(value) and metadata[name] == value
            for name, value in expected_metadata.items()
        ),
        "private_target_binding",
    )
    observed = metadata["verified_at"]
    require(
        type(observed) in (int, float)
        and math.isfinite(observed)
        and now - 900 <= observed <= now + 30,
        "target_metadata_freshness",
    )


def unseal(encoded: str, password: str) -> dict[str, Any]:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    require(isinstance(encoded, str) and len(encoded) <= 16384, "envelope_size")
    blob = base64.b64decode(encoded, validate=True)
    require(len(blob) >= 60, "sealed_request")
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=blob[:32], info=AAD).derive(
        password.encode()
    )
    compressed = AESGCM(key).decrypt(blob[32:44], blob[44:], AAD)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(compressed, 16385)
    require(
        len(raw) <= 16384
        and decoder.eof
        and not decoder.unused_data
        and not decoder.unconsumed_tail,
        "request_size",
    )

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for name, value in pairs:
            require(name not in result, "duplicate_request_key")
            result[name] = value
        return result

    payload = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(payload, dict), "request_object")
    return payload


def read_authority(connection: Any) -> dict[str, bool]:
    """Real SELECT-only catalog probe; false capabilities are findings, not failures."""
    require(
        connection.execute("SELECT current_setting('transaction_read_only')").fetchone() == ("on",),
        "readonly_session",
    )
    require(
        connection.execute("SELECT current_user,session_user").fetchone()
        == ("marathon_bootstrap", "marathon_bootstrap"),
        "bootstrap_binding",
    )
    require(
        connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
        == [("0016",)],
        "head_0016",
    )
    role = connection.execute(
        "SELECT rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication "
        "FROM pg_roles WHERE rolname=session_user"
    ).fetchone()
    require(
        role is not None and role[0:2] == (False, False) and role[4:] == (True, False),
        "master_authority",
    )
    function = connection.execute(
        "SELECT p.oid,pg_get_userbyid(p.proowner),p.prosecdef,p.provolatile::text "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='marathon' AND p.proname='assert_platform_admin' "
        "AND p.proargtypes='2950'::oidvector"
    ).fetchall()
    require(len(function) == 1 and function[0][1:] == (OWNER, True, "s"), "exact_function_contract")
    oid = function[0][0]
    acl = connection.execute(
        "SELECT pg_get_userbyid(a.grantee),pg_get_userbyid(a.grantor),"
        "a.privilege_type,a.is_grantable FROM pg_proc p "
        "CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a "
        "WHERE p.oid=%s ORDER BY 1,2,3,4",
        (oid,),
    ).fetchall()
    require(
        acl
        == [
            ("marathon_failed_job_resolver", OWNER, "EXECUTE", False),
            (OWNER, OWNER, "EXECUTE", False),
        ],
        "exact_function_acl",
    )
    require(
        connection.execute(
            "SELECT NOT EXISTS(SELECT 1 FROM pg_auth_members m JOIN pg_roles r "
            "ON r.oid IN (m.roleid,m.member) WHERE r.rolname=%s)",
            (OWNER,),
        ).fetchone()
        == (True,),
        "definer_zero_memberships",
    )
    capabilities = connection.execute(
        "SELECT "
        "EXISTS(SELECT 1 FROM pg_roles WHERE rolname='rds_superuser' "
        "AND pg_has_role(session_user,oid,'MEMBER')),"
        "pg_has_role(session_user,%s,'MEMBER WITH ADMIN OPTION'),"
        "pg_has_role(session_user,%s,'SET'),pg_has_role(session_user,%s,'USAGE'),"
        "pg_has_role(session_user,%s,'MEMBER'),"
        "has_function_privilege(session_user,%s,'EXECUTE WITH GRANT OPTION'),"
        "has_function_privilege('marathon_schema_owner',%s,'EXECUTE WITH GRANT OPTION')",
        (OWNER, OWNER, OWNER, OWNER, oid, oid),
    ).fetchone()
    require(
        capabilities is not None and all(type(value) is bool for value in capabilities),
        "capability_types",
    )
    return {
        "authority_probe_verified": True,
        "select_only_session": True,
        "schema_0016": True,
        "exact_function_owner_and_acl": True,
        "existing_definer_zero_memberships": True,
        "master_rds_superuser": capabilities[0],
        "master_admin_function_owner": capabilities[1],
        "master_set_function_owner": capabilities[2],
        "master_inherits_function_owner": capabilities[3],
        "master_member_function_owner": capabilities[4],
        "master_function_grant_option": capabilities[5],
        "schema_owner_function_grant_option": capabilities[6],
        "master_createrole": role[2],
        "master_createdb": role[3],
    }


def run(source: bytes) -> dict[str, bool]:
    import psycopg

    from marathon_api.hosted_runtime import aws_client, bootstrap_secret, database_url

    require(
        not any(name.startswith("AWS_ENDPOINT_URL") for name in os.environ), "endpoint_override"
    )
    identity = aws_client("sts").get_caller_identity()
    require(
        identity.get("Account") == ACCOUNT
        and re.fullmatch(
            rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-Initializer/[A-Za-z0-9+=,.@_-]+",
            str(identity.get("Arn", "")),
        ),
        "private_initializer_role",
    )
    arn = os.environ["MARATHON_BOOTSTRAP_SECRET_ARN"]
    require(arn.startswith(f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:"), "secret_binding")
    secret = bootstrap_secret(aws_client("secretsmanager"), arn)
    payload = unseal(os.environ["MARATHON_AUTHORITY_SEALED"], secret["password"])
    validate_request(payload, source, time.time())
    require(payload["bootstrap_secret_arn"] == arn, "existing_bootstrap_secret_binding")
    dsn = database_url(secret, HOST, os.environ["MARATHON_DB_SSLROOTCERT"]).replace(
        "postgresql+psycopg://",
        "postgresql://",
        1,
    )
    with psycopg.connect(
        dsn,
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=10000 "
        "-c lock_timeout=2000 -c idle_in_transaction_session_timeout=15000 "
        "-c search_path=pg_catalog,marathon,pg_temp",
    ) as connection:
        require(connection.info.server_version == 170011, "postgres_version")
        require(
            connection.execute(
                "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()",
            ).fetchone()
            == (True,),
            "tls_session",
        )
        return read_authority(connection)


def main() -> int:
    logging.disable(logging.CRITICAL)
    try:
        exact = globals().get("SOURCE")
        source = exact.encode() if isinstance(exact, str) else Path(__file__).read_bytes()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            result = run(source)
        print(json.dumps(result, sort_keys=True))
        return 0
    except BaseException as error:
        print(
            json.dumps(
                {
                    "authority_probe_verified": False,
                    "label": str(error)
                    if isinstance(error, ProbeError)
                    else "authority_probe_failed",
                },
                sort_keys=True,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
