"""P5-002 payment provider webhooks (unauthenticated, signature-verified).

Registered in main.py by the P4-P6 shared contract; the implementation lives in
marathon_api.payment_webhook_routes. P5-012 adds the PayFast simulation's pages
(marathon_api.payfast_simulator_routes), which answer 404 unless that simulation runs.
"""

from fastapi import APIRouter

from marathon_api.payfast_simulator_routes import router as simulator_router
from marathon_api.payment_webhook_routes import router as webhook_router

router = APIRouter()
router.include_router(webhook_router)
router.include_router(simulator_router)

__all__ = ["router"]
