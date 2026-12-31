"""Per-application state shared by routers. Built once in create_app, never per request."""

from dataclasses import dataclass, field

from fastapi import Request

from marathon_api.auth import StaffVerifier
from marathon_api.database import Database
from marathon_api.email_sender import EmailSender
from marathon_api.identity import IdentityProvisioner
from marathon_api.participant import Credentials
from marathon_api.settings import Settings
from marathon_api.statistics import CountLimiter
from marathon_api.storage import ObjectStorage
from marathon_api.worker.queue import Queue


@dataclass(frozen=True)
class AppContext:
    config: Settings
    db: Database
    staff_verifier: StaffVerifier
    credentials: Credentials
    provisioner: IdentityProvisioner | None = None
    storage: ObjectStorage | None = None
    queue: Queue | None = None
    email_sender: EmailSender | None = None
    count_limiter: CountLimiter = field(default_factory=CountLimiter)


def get_context(request: Request) -> AppContext:
    context: AppContext = request.app.state.context
    return context
