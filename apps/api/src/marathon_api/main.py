from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from marathon_api import http
from marathon_api.auth import CognitoVerifier, StaffVerifier
from marathon_api.cognito_provisioner import configured_provisioner
from marathon_api.context import AppContext
from marathon_api.database import Database
from marathon_api.identity import IdentityProvisioner
from marathon_api.participant import Credentials
from marathon_api.routers import (
    admin,
    events,
    health,
    onboarding,
    organizer,
    participant,
    pricing,
    public,
    roster,
    staff,
)
from marathon_api.settings import Settings
from marathon_api.storage import LocalDiskStorage


def create_app(
    settings: Settings | None = None,
    *,
    verifier: StaffVerifier | None = None,
    provisioner: IdentityProvisioner | None = None,
) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    if (verifier is not None or provisioner is not None) and config.environment != "test":
        raise RuntimeError("Injected identity adapters are test-only")
    db = Database(config)
    context = AppContext(
        config=config,
        db=db,
        staff_verifier=verifier or CognitoVerifier(config.cognito_issuer, config.cognito_client_id),
        credentials=Credentials(config),
        provisioner=provisioner or configured_provisioner(config),
        storage=(
            LocalDiskStorage(config.branding_storage_dir) if config.branding_storage_dir else None
        ),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            db.verify()
            yield
        finally:
            db.close()

    app = FastAPI(title="Marathon Photo API", version="0.1.0", lifespan=lifespan)
    app.state.db = db
    app.state.context = context
    http.install(app)
    app.include_router(health.router)
    app.include_router(organizer.router)
    app.include_router(participant.router)
    app.include_router(events.router)
    app.include_router(roster.router)
    app.include_router(pricing.router)
    app.include_router(public.router)
    app.include_router(staff.router)
    app.include_router(onboarding.router)
    app.include_router(admin.router)
    return app
