import os
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from marathon_api import aws_clients
from marathon_api.errors import denied
from marathon_api.main import create_app
from marathon_api.routers import public as public_router
from marathon_api.settings import Settings

ORG_A = UUID("10000000-0000-4000-8000-000000000001")
ORG_B = UUID("10000000-0000-4000-8000-000000000002")
EVENT_A = UUID("13000000-0000-4000-8000-000000000001")
EVENT_B = UUID("13000000-0000-4000-8000-000000000002")
EVENT_OTHER = UUID("13000000-0000-4000-8000-000000000003")
REG_A = UUID("14000000-0000-4000-8000-000000000001")


class TestVerifier:
    __test__ = False

    def verify(self, token):
        if token not in {
            "owner-a",
            "owner-b",
            "photographer-a",
            "stranger",
            "platform-admin",
            "admin-a",
            "billing-a",
        }:
            raise denied(401)
        return token


def _test_file(item):
    return item.nodeid.split("::")[0]


def pytest_collection_modifyitems(config, items):
    """CI only: MARATHON_TEST_SHARD="i/n" keeps shard i of n, splitting by whole test files.

    Files are assigned largest-first to the shard with the fewest tests, so every shard
    computes the same split from the same collection and each file runs in exactly one.
    """
    spec = os.environ.get("MARATHON_TEST_SHARD")
    if not spec:
        return
    index, total = (int(part) for part in spec.split("/"))
    if not 1 <= index <= total:
        raise pytest.UsageError("MARATHON_TEST_SHARD must be i/n with 1 <= i <= n")
    counts: dict[str, int] = {}
    for item in items:
        counts[_test_file(item)] = counts.get(_test_file(item), 0) + 1
    loads = [0] * total
    owner = {}
    for name in sorted(counts, key=lambda name: (-counts[name], name)):
        shard = loads.index(min(loads))
        owner[name] = shard + 1
        loads[shard] += counts[name]
    keep = [item for item in items if owner[_test_file(item)] == index]
    dropped = [item for item in items if owner[_test_file(item)] != index]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = keep


@pytest.fixture(scope="session")
def settings():
    if not os.environ.get("MARATHON_TEST_DSN"):
        pytest.skip("Use scripts/db.py test for isolated real PostgreSQL integration tests")
    return Settings()


@pytest.fixture(scope="session")
def seeded(settings):
    dsn = os.environ["MARATHON_TEST_DSN"]
    with psycopg.connect(dsn) as conn:
        assert (
            conn.execute("SELECT current_database()")
            .fetchone()[0]
            .startswith("marathon_photo_test_")
        )
        conn.execute("""
            INSERT INTO marathon.organizations(id,name,slug) VALUES
              ('10000000-0000-4000-8000-000000000001','Synthetic A','synthetic-a'),
              ('10000000-0000-4000-8000-000000000002','Synthetic B','synthetic-b');
            INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES
              ('11000000-0000-4000-8000-000000000001','owner-a','a@example.invalid'),
              ('11000000-0000-4000-8000-000000000002','owner-b','b@example.invalid'),
              ('11000000-0000-4000-8000-000000000003','photographer-a','photo@example.invalid'),
              ('11000000-0000-4000-8000-000000000004','stranger','stranger@example.invalid');
            INSERT INTO marathon.organization_memberships
              (id,organization_id,user_id,role,status) VALUES
              ('12000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
               '11000000-0000-4000-8000-000000000001','owner','active'),
              ('12000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002',
               '11000000-0000-4000-8000-000000000002','owner','active'),
              ('12000000-0000-4000-8000-000000000003','10000000-0000-4000-8000-000000000001',
               '11000000-0000-4000-8000-000000000003','photographer','active');
            INSERT INTO marathon.events(id,organization_id,name,slug) VALUES
              ('13000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','A','a'),
              ('13000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002','B','b'),
              ('13000000-0000-4000-8000-000000000003','10000000-0000-4000-8000-000000000001','Other','other');
            INSERT INTO marathon.event_staff_assignments
              (id,organization_id,event_id,membership_id,event_role) VALUES
              ('19000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
               '13000000-0000-4000-8000-000000000001','12000000-0000-4000-8000-000000000003','photographer');
            INSERT INTO marathon.registrations
              (id,organization_id,event_id,bib_number,email_normalized) VALUES
              ('14000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
               '13000000-0000-4000-8000-000000000001','0001','runner@example.invalid');
        """)
    yield


def approve_events():
    """P6-067: what a platform admin does in Approvals, for tests about something else."""
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("""
            UPDATE marathon.event_reviews r SET listing_status='approved', listing_reason=NULL,
              approved_logo_key=e.logo_object_key, approved_cover_key=e.cover_object_key,
              rejected_logo_key=NULL, logo_reason=NULL, rejected_cover_key=NULL, cover_reason=NULL
            FROM marathon.events e WHERE e.id = r.event_id AND e.status='published'
        """)


@pytest.fixture
def client(settings, seeded):
    with TestClient(
        create_app(settings, verifier=TestVerifier()), base_url="https://testserver"
    ) as c:
        yield c
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("UPDATE marathon.organizations SET status='active'")
        conn.execute("UPDATE marathon.app_users SET status='active'")
        conn.execute("UPDATE marathon.organization_memberships SET status='active'")
        conn.execute("UPDATE marathon.event_staff_assignments SET status='active'")
        conn.execute("UPDATE marathon.registrations SET status='active'")


@pytest.fixture(autouse=True)
def _fresh_process_caches():
    """The process keeps one ambient S3 client and recently served public images; tests that
    patch boto3 or storage must not see another test's copies."""
    aws_clients._ambient_client.cache_clear()
    public_router.PUBLIC_IMAGES.clear()
    yield
