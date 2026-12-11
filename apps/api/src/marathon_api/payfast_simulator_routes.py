"""P5-012 the pretend PayFast's payment page and the platform admin's refund switch.

These routes exist only while the PayFast simulation is the active payment adapter
(environment=test with it installed, or a development stack with
MARATHON_PAYMENT_TEST_MODE; never production). Otherwise they answer 404.

The payment page is opened the way PayFast's is: the runner's browser posts the checkout
form (token, basket, amount, return addresses) to PostTransaction. No participant session
or Origin is involved, as with a real gateway on another site: the signed token is the only
authority, it names one payment and it stops working when the payment window ends. The page
asks for no card, wallet or bank details. A choice on the page sends the browser back to
the shop's return address and, separately, sends PayFast's notification through the
verified webhook path; only that notification changes an order.

Tokens, form bodies and return addresses never reach logs or error bodies. The pages carry
no script and a strict content security policy.

Exposed to main.py through routers/payment_webhooks.py (P4-P6 shared contract).
"""

import html
import logging
import math
import re
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from marathon_api import admin
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.errors import denied
from marathon_api.payfast import (
    OUTCOMES,
    POST_TRANSACTION_PATH,
    SIMULATOR_PREFIX,
    SUCCESS_CODE,
    PayFastAdapter,
    PayFastSimulator,
    SimulatedPayment,
    SimulatorRefused,
    form_fields,
)
from marathon_api.payments import payment_adapter
from marathon_api.schemas import RequestModel, ResponseModel

router = APIRouter()
log = logging.getLogger("marathon.payments")

MAX_FORM_BYTES = 16384
DECISION_PATH = SIMULATOR_PREFIX + "/decision"

_STYLE = """
body{margin:0;background:#f4f5f7;color:#16181d;font:16px/1.5 system-ui,-apple-system,"Segoe UI",
Roboto,Arial,sans-serif}
main{max-width:520px;margin:0 auto;padding:24px 16px 48px}
.flag{display:inline-block;margin:0 0 12px;padding:4px 10px;border-radius:999px;
background:#fff3cd;border:1px solid #d9a400;color:#5c4400;font-weight:600;font-size:14px}
h1{font-size:24px;margin:0 0 8px}
.card{background:#fff;border:1px solid #d5d8de;border-radius:10px;padding:16px;margin:16px 0}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;margin:0}
dt{color:#555c68}dd{margin:0;font-weight:600;overflow-wrap:anywhere}
.buttons{display:grid;gap:10px;margin:16px 0}
button{font:inherit;padding:12px 16px;border-radius:8px;border:1px solid #9aa1ad;
background:#fff;color:#16181d;cursor:pointer}
button.primary{background:#0b6b3a;border-color:#0b6b3a;color:#fff;font-weight:600}
button:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid #1a73e8;
outline-offset:2px}
details{margin-top:8px}summary{cursor:pointer;font-weight:600}
label{display:block;margin:8px 0}
.note{color:#555c68;font-size:14px}
a{color:#0b57d0}
"""


class NextRefund(RequestModel):
    """How the pretend PayFast answers the next refund request."""

    outcome: Literal["approved", "declined"]


class NextRefundView(ResponseModel):
    outcome: Literal["approved", "declined"]


def _simulator(request: Request, context: AppContext) -> PayFastSimulator:
    adapter = payment_adapter(request.app, context.config)
    if not isinstance(adapter, PayFastAdapter) or not isinstance(adapter.service, PayFastSimulator):
        raise denied(404)
    return adapter.service


async def _form(request: Request) -> dict[str, str]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise denied(415)
    declared = request.headers.get("content-length")
    if declared is not None and (
        not re.fullmatch(r"[0-9]+", declared) or int(declared) > MAX_FORM_BYTES
    ):
        raise denied(413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_FORM_BYTES:
            raise denied(413)
    try:
        return form_fields(bytes(body))
    except ValueError:
        raise denied(400) from None


def _page(context: AppContext, body: str, status: int = 200) -> HTMLResponse:
    # After a choice the browser is redirected to the shop, which form-action must allow.
    shop = context.config.allowed_origin
    policy = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        f"form-action 'self' {shop}; base-uri 'none'; frame-ancestors 'none'"
    )
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex, nofollow">'
        f"<title>PayFast simulation</title><style>{_STYLE}</style></head>"
        f'<body><main><p class="flag">Simulation · no money moves</p>{body}</main></body></html>'
    )
    return HTMLResponse(
        document,
        status_code=status,
        headers={
            "Content-Security-Policy": policy,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        },
    )


_REFUSED = {
    "expired": (
        410,
        "This payment page has closed. If you did not pay here, nothing is charged: the shop "
        "ends the order by itself within a few minutes, and then you can choose your photos "
        "again.",
    ),
    "busy": (
        503,
        "The payment simulation is busy. Nothing was decided. Wait a moment, then go back "
        "and try again.",
    ),
    "invalid": (
        400,
        "This payment could not be opened. Nothing was paid. Go back to the shop and try again.",
    ),
}


def _refused_page(context: AppContext, reason: str) -> HTMLResponse:
    shop = html.escape(context.config.allowed_origin, quote=True)
    status, message = _REFUSED.get(reason, _REFUSED["invalid"])
    return _page(
        context,
        f'<h1>PayFast simulation</h1><div class="card"><p>{message}</p>'
        f'<p><a href="{shop}">Back to the shop</a></p></div>',
        status=status,
    )


def _payment_page(
    context: AppContext,
    simulator: PayFastSimulator,
    payment: SimulatedPayment,
    token: str,
    now: datetime,
    note: str | None = None,
) -> HTMLResponse:
    def e(value: str) -> str:
        return html.escape(value, quote=True)

    amount = f"{e(payment.currency)} {e(payment.amount)}"
    left = max(1, math.ceil((payment.expires_at - now.timestamp()) / 60))
    closes = (
        datetime.fromtimestamp(payment.expires_at, UTC).strftime("%H:%M UTC")
        + f" (about {left} minute{'' if left == 1 else 's'} from now)"
    )
    hidden = f'<input type="hidden" name="token" value="{e(token)}">'
    parts = [
        "<h1>PayFast simulation</h1>",
        "<p>This page stands in for PayFast's payment page while the shop is tested. It asks "
        "for no card, wallet or bank details: never enter real ones here.</p>",
    ]
    if note:
        parts.append(f'<div class="card" role="status"><p>{e(note)}</p></div>')
    parts.append(
        '<div class="card"><dl>'
        f"<dt>Pay to</dt><dd>Marathon Photo</dd><dt>Amount</dt><dd>{amount}</dd>"
        f"<dt>Basket</dt><dd>{e(payment.basket_id)}</dd>"
        f"<dt>Open until</dt><dd>{closes}</dd></dl></div>"
    )
    decided = simulator.remembered(payment)
    if decided is not None:
        # A payment is finished once; only its confirmation can be sent again.
        result = "paid" if decided["err_code"] == SUCCESS_CODE else "not paid"
        if decided.get("transaction_amount", payment.amount) != payment.amount:
            result += ", with a different amount in the confirmation"
            hint = (
                "Sending it again sends the same confirmation: the shop records the payment "
                "to refund and the order ends by itself."
            )
        else:
            hint = "If the shop has not heard, send PayFast's confirmation again."
        parts.append(
            f'<div class="card"><p>You already finished this payment here: <strong>{result}'
            f"</strong>. {hint}</p>"
            f'<form method="post" action="{DECISION_PATH}">{hidden}'
            '<button name="choice" value="resend">Send the confirmation again</button>'
            "</form></div>"
        )
        return _page(context, "".join(parts))
    parts.append(
        f'<form method="post" action="{DECISION_PATH}">{hidden}'
        '<div class="buttons">'
        f'<button class="primary" name="choice" value="paid">Pay {amount}</button>'
        '<button name="choice" value="declined">Payment declined</button>'
        '<button name="choice" value="cancelled">Cancel and return to the shop</button>'
        "</div>"
        "<details><summary>Tester options</summary>"
        '<p class="note">How PayFast\'s confirmation reaches the shop after your choice. '
        "The browser goes back to the shop straight away in every case.</p>"
        '<label><input type="radio" name="scenario" value="normal" checked> '
        "Normal: a few seconds later</label>"
        '<label><input type="radio" name="scenario" value="late"> '
        "Late: about 30 seconds later</label>"
        '<label><input type="radio" name="scenario" value="twice"> Sent twice</label>'
        '<label><input type="radio" name="scenario" value="held"> '
        "Not sent: come back with Finish paying in the shop and send it from this page"
        "</label>"
        '<label><input type="radio" name="scenario" value="wrong_amount"> '
        "Sent with a different amount (Pay only)</label>"
        "</details></form>"
        '<p class="note">The shop cancels this order by itself if it hears nothing before '
        "the time above, plus a short margin. A confirmation that arrives later is recorded "
        "as a payment to refund.</p>"
    )
    return _page(context, "".join(parts))


@router.post(SIMULATOR_PREFIX + POST_TRANSACTION_PATH, response_class=HTMLResponse)
async def open_payment_page(request: Request, context: ContextDep) -> HTMLResponse:
    """PayFast's PostTransaction as the simulation serves it: the payment page."""
    simulator = _simulator(request, context)
    form = await _form(request)
    now = datetime.now(UTC)
    try:
        payment = simulator.open(form, now)
    except SimulatorRefused as exc:
        return _refused_page(context, exc.reason)
    return _payment_page(context, simulator, payment, form["token"], now)


@router.post(
    DECISION_PATH,
    response_class=HTMLResponse,
    responses={303: {"description": "Back to the shop's return address"}},
)
async def decide_payment(request: Request, context: ContextDep) -> Response:
    """The tester's choice on the payment page."""
    simulator = _simulator(request, context)
    form = await _form(request)
    token = form.get("token", "")
    choice = form.get("choice", "")
    now = datetime.now(UTC)
    try:
        payment = simulator.read_token(token, now)
        if choice == "resend":
            notes = {
                "sent": "The confirmation was sent again.",
                "on_its_way": "The confirmation is already on its way. Wait a few seconds.",
                "nothing": "There is nothing to send again. Choose an outcome below.",
            }
            note = notes[simulator.resend(payment)]
            return _payment_page(context, simulator, payment, token, now, note)
        if choice not in OUTCOMES:
            raise SimulatorRefused("invalid")
        target = simulator.decide(payment, choice, form.get("scenario", "normal"))
    except SimulatorRefused as exc:
        if exc.reason == "decided":
            note = "This payment was already finished here. A payment is finished once."
            return _payment_page(context, simulator, payment, token, now, note)
        return _refused_page(context, exc.reason)
    return RedirectResponse(target, status_code=303)


def _require_platform_admin(context: AppContext, actor_user_id: object) -> None:
    with admin.admin_session(context.db) as session:
        admin._require_admin(session, actor_user_id)  # type: ignore[arg-type]


def _view(simulator: PayFastSimulator) -> NextRefundView:
    return NextRefundView(outcome="declined" if simulator.decline_next_refund else "approved")


@router.get("/v1/admin/payment-simulator/next-refund", response_model=NextRefundView)
def get_next_refund(request: Request, actor: StaffDep, context: ContextDep) -> NextRefundView:
    _require_platform_admin(context, actor.user_id)
    return _view(_simulator(request, context))


@router.put("/v1/admin/payment-simulator/next-refund", response_model=NextRefundView)
def set_next_refund(
    body: NextRefund, request: Request, actor: StaffDep, context: ContextDep
) -> NextRefundView:
    """Platform admins only: make the pretend PayFast decline (or approve) the next refund
    request. The switch covers one refund, in any organization, and is forgotten when the
    API restarts."""
    _require_platform_admin(context, actor.user_id)
    simulator = _simulator(request, context)
    simulator.decline_next_refund = body.outcome == "declined"
    # Platform audit rows are written only by the database's admin functions, and this
    # switch has none (it changes no data): one fixed line names the admin and the value.
    log.info(
        "payment simulation: next refund set to %s by platform admin %s",
        body.outcome,
        actor.user_id,
    )
    return _view(simulator)
