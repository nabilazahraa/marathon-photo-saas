"""P5-002 payment provider webhooks (unauthenticated, signature-verified).

Registered in main.py by the P4-P6 shared contract; the implementation lives in
marathon_api.payment_webhook_routes.
"""

from marathon_api.payment_webhook_routes import router

__all__ = ["router"]
