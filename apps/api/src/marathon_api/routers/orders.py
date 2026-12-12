"""P5-001 participant orders, checkout and event gallery mode.

Registered in main.py by the P4-P6 shared contract (docs/exec-plans/p4-p6-shared-contract.md).
The routes live in marathon_api.orders_routes; this module exposes its router.
"""

from marathon_api.coupons_routes import router as coupons_router
from marathon_api.orders_routes import router

# P5-013 coupons: organizer coupon routes and the runner's coupon check.
router.include_router(coupons_router)

__all__ = ["router"]
