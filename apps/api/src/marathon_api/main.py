from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from marathon_api import http
from marathon_api.auth import CognitoVerifier, StaffVerifier
from marathon_api.cognito_provisioner import configured_provisioner
from marathon_api.context import AppContext
from marathon_api.database import Database
from marathon_api.email_sender import EmailSender, configured_email_sender
from marathon_api.identity import IdentityProvisioner
from marathon_api.participant import Credentials
from marathon_api.routers import (
    admin,
    entitlements,
    events,
    face,
    health,
    invoices,
    merchant_accounts,
    onboarding,
    orders,
    organizer,
    participant,
    participant_gallery,
    payment_webhooks,
    photo_emails,
    pricing,
    privacy_staff,
    public,
    roster,
    staff,
    statistics,
    support,
)
from marathon_api.settings import Settings
from marathon_api.storage import LocalDiskStorage


def create_app(
    settings: Settings | None = None,
    *,
    verifier: StaffVerifier | None = None,
    provisioner: IdentityProvisioner | None = None,
    email_sender: EmailSender | None = None,
) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    injected = (verifier, provisioner, email_sender)
    if any(adapter is not None for adapter in injected) and config.environment != "test":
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
        email_sender=(
            email_sender if email_sender is not None else configured_email_sender(config)
        ),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            db.verify()
            yield
        finally:
            db.close()

    app = FastAPI(title="Fotosho API", version="0.1.0", lifespan=lifespan)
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
    # P4-P6 shared contract: one router per task area, filled by that task only.
    app.include_router(participant_gallery.router)  # P4-002
    app.include_router(face.router)  # P4-003
    app.include_router(privacy_staff.router)  # P4-004
    app.include_router(orders.router)  # P5-001
    app.include_router(payment_webhooks.router)  # P5-002
    app.include_router(entitlements.router)  # P5-003
    app.include_router(invoices.router)  # P5-004
    app.include_router(merchant_accounts.router)  # P5-005
    app.include_router(support.router)  # P6-063
    app.include_router(statistics.router)  # P6-065
    app.include_router(photo_emails.router)  # P6-069
    return app
