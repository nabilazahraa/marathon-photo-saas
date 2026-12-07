"""P5-002 payment provider webhooks (unauthenticated, signature-verified).

Empty until that task fills it. Registered in main.py by the P4-P6 shared contract
(docs/exec-plans/p4-p6-shared-contract.md); the task edits this module, not main.py.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/v1/webhooks/payments")
