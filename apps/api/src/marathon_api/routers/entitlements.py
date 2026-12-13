"""P5-003 entitlements, downloads, organizer orders and refunds.

Registered in main.py by the P4-P6 shared contract; the implementation lives in
marathon_api.entitlements_routes. The Phase 2 placeholder for
/organizer/events/{eventId}/orders was removed from routers/organizer.py, the one edit to
that module the contract allows.
"""

from marathon_api.entitlements_routes import router
from marathon_api.sales_routes import router as sales_router

# P5-014 sales insights, searchable orders and order details (read only).
router.include_router(sales_router)

__all__ = ["router"]
