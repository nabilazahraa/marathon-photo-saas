import hashlib
import runpy
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import make_url

from marathon_api.hosted_runtime import bootstrap_secret, database_url, login_secret
from marathon_api.initialize_hosted import release_roles, verify_release

ROOT = Path(__file__).resolve().parents[3]


def test_initializer_release_is_frozen_and_pinned_through_expected_head():
    verify_release(ROOT)
    roles = release_roles(ROOT)
    assert "marathon_app_role" in roles
    assert "marathon_bib_matching" in roles
    assert "marathon_photo_deletion" in roles
    assert "marathon_face_retention" in roles
    assert "marathon_face_search" in roles
    assert all(role.startswith("marathon_") for role in roles)


def test_worker_zip_is_reproducible_and_certificate_is_pinned(tmp_path):
    module = runpy.run_path(str(ROOT / "scripts/package_worker.py"))
    ca = module["verify_ca"](ROOT)
    assert ca.is_file()
    source = tmp_path / "asset"
    source.mkdir()
    (source / "index.py").write_text("from marathon_api.worker.lambda_handler import handler\n")
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    assert module["deterministic_zip"](source, first) == module["deterministic_zip"](source, second)
    assert (
        hashlib.sha256(first.read_bytes()).digest() == hashlib.sha256(second.read_bytes()).digest()
    )
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == ["index.py"]
        assert archive.getinfo("index.py").date_time == (2020, 1, 1, 0, 0, 0)
    (source / "unsafe.pyc").write_bytes(b"synthetic")
    with pytest.raises(ValueError, match="unreviewed_package_entry"):
        module["deterministic_zip"](source, tmp_path / "bad.zip")


def test_hosted_database_urls_pin_tls_and_reject_local_or_foreign_hosts():
    secret = {"username": "marathon_app", "password": "synthetic", "dbname": "marathon_photo_dev"}
    url = make_url(
        database_url(secret, "synthetic.abc.us-east-1.rds.amazonaws.com", "/app/certs/ca.pem")
    )
    assert url.query == {"sslmode": "verify-full", "sslrootcert": "/app/certs/ca.pem"}
    for host in ["localhost", "127.0.0.1", "x.us-west-2.rds.amazonaws.com", "x.invalid"]:
        with pytest.raises(ValueError):
            database_url(secret, host, "/app/certs/ca.pem")


def test_runtime_secrets_cannot_select_another_principal_or_database():
    import json

    client = Mock()
    for value in [
        {
            "username": "marathon_worker",
            "password": "synthetic" * 8,
            "dbname": "marathon_photo_dev",
        },
        {"username": "marathon_app", "password": "synthetic" * 8, "dbname": "postgres"},
    ]:
        client.get_secret_value.return_value = {"SecretString": json.dumps(value)}
        with pytest.raises(ValueError):
            login_secret(client, "synthetic-secret", "app")
    client.get_secret_value.return_value = {
        "SecretString": json.dumps(
            {
                "username": "marathon_bootstrap",
                "password": "synthetic" * 8,
            }
        )
    }
    assert bootstrap_secret(client, "synthetic-secret")["dbname"] == "marathon_photo_dev"
