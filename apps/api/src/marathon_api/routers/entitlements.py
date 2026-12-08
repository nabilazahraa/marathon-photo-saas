"""P5-003 entitlements, downloads, organizer orders and refunds.

Registered in main.py by the P4-P6 shared contract; the implementation lives in
marathon_api.entitlements_routes. The Phase 2 placeholder for
/organizer/events/{eventId}/orders was removed from routers/organizer.py, the one edit to
that module the contract allows.
"""

from marathon_api.entitlements_routes import router

__all__ = ["router"]
