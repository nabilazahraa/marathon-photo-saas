"""P5-002 payment reconciliation: compare the provider's records with stored payments for
one merchant account and record every mismatch.

Findings go to marathon.payment_reconciliation_findings under one run id; nothing else is
changed (no order, attempt or entitlement is touched). Scheduling the job on the hosted
stack belongs to operations (Track D); the provider-specific listing comes with the real
adapter. Findings carry provider payment references only: no amounts from the provider,
bodies or participant data.
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import text

from marathon_api.context import AppContext
from marathon_api.payments import PaymentAdapter

# Local attempt status -> the provider status it should match.
EXPECTED_PROVIDER_STATUS = {
    "initiated": "pending",
    "pending": "pending",
    "succeeded": "succeeded",
    "failed": "failed",
    "cancelled": "cancelled",
}


@dataclass(frozen=True)
class Finding:
    provider_payment_reference: str
    kind: str
    payment_attempt_id: UUID | None


def reconcile(
    context: AppContext,
    adapter: PaymentAdapter,
    organization_id: UUID,
    merchant_account_id: UUID,
) -> tuple[UUID, list[Finding]]:
    """Run one reconciliation for a merchant account. Returns the run id and findings."""
    provider_payments = {
        payment.provider_payment_reference: payment
        for payment in adapter.list_payments(merchant_account_id)
    }
    run_id = uuid4()
    findings: list[Finding] = []
    with context.db.tenant(organization_id) as session:
        local = {
            row["provider_payment_reference"]: row
            for row in session.execute(
                text(
                    """SELECT id, provider_payment_reference, amount_minor, currency, status
                       FROM marathon.payment_attempts
                       WHERE organization_id=:o AND merchant_account_id=:m AND provider=:p
                         AND provider_payment_reference IS NOT NULL"""
                ),
                {"o": organization_id, "m": merchant_account_id, "p": adapter.provider},
            ).mappings()
        }
        flagged = {
            row["provider_payment_reference"]: row["payment_attempt_id"]
            for row in session.execute(
                text(
                    """SELECT provider_payment_reference, payment_attempt_id
                       FROM marathon.payment_captures_to_refund
                       WHERE organization_id=:o AND merchant_account_id=:m AND provider=:p"""
                ),
                {"o": organization_id, "m": merchant_account_id, "p": adapter.provider},
            ).mappings()
        }
        for reference, payment in sorted(provider_payments.items()):
            attempt = local.get(reference)
            if attempt is None:
                if reference in flagged:
                    findings.append(Finding(reference, "duplicate_capture", flagged[reference]))
                else:
                    findings.append(Finding(reference, "missing_locally", None))
                continue
            if payment.amount_minor != attempt["amount_minor"]:
                findings.append(Finding(reference, "amount_mismatch", attempt["id"]))
            if payment.currency != attempt["currency"]:
                findings.append(Finding(reference, "currency_mismatch", attempt["id"]))
            if payment.status != EXPECTED_PROVIDER_STATUS[attempt["status"]]:
                findings.append(Finding(reference, "status_mismatch", attempt["id"]))
        for reference, attempt in sorted(local.items()):
            if reference not in provider_payments:
                findings.append(Finding(reference, "missing_at_provider", attempt["id"]))
        for finding in findings:
            session.execute(
                text(
                    """INSERT INTO marathon.payment_reconciliation_findings
                         (organization_id, run_id, merchant_account_id, provider,
                          provider_payment_reference, payment_attempt_id, kind)
                       VALUES (:o, :run, :m, :p, :ref, :a, :kind)"""
                ),
                {
                    "o": organization_id,
                    "run": run_id,
                    "m": merchant_account_id,
                    "p": adapter.provider,
                    "ref": finding.provider_payment_reference,
                    "a": finding.payment_attempt_id,
                    "kind": finding.kind,
                },
            )
    return run_id, findings
