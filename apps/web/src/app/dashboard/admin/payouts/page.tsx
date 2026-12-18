import type { CSSProperties } from "react";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { FEE_WORDS } from "../../../../lib/admin-portal.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import {
  PAYOUT_LIST_LIMIT, barShares, isBelowZero, lastPayout, money, paidOnLabel, paidOutTotals,
} from "../../../../lib/org-payouts.ts";
import type { Balance, OrganizerPayouts } from "../../../../lib/payouts.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { ApiError } from "../../../../lib/api-client.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { recordPayout, setNextRefund } from "./actions.ts";
import { AdminHead } from "../AdminParts.tsx";
import "../../o/[orgId]/(org)/payouts/payouts.css";

/** P5-012: the payment simulation's next-refund switch, or null where the simulation does
 * not run (the API answers 404) or cannot be read. */
async function nextRefund(get: () => Promise<{ outcome: "approved" | "declined" }>): Promise<"approved" | "declined" | null> {
  try {
    const { outcome } = await get();
    return outcome === "declined" ? "declined" : "approved";
  } catch (error) {
    if (error instanceof ApiError) return null;
    throw error;
  }
}

/** One currency's balance from fotosho's side, as the API adds it up: sales, minus confirmed
 * refunds, minus payouts. The round 30 ledger (P6-034); no fee or payable amount is worked out. */
function Ledger({ balance, name, several }: { balance: Balance; name: string; several: boolean }) {
  const below = isBelowZero(balance.balanceMinor);
  const shares = barShares(balance);
  const id = `hm-ad-bal-${balance.currency}`;
  return (
    <section className="hm-po-sec" aria-labelledby={id}>
      <div className="hm-po-sec__head">
        <div>
          <h2 id={id}>{several ? `The ${balance.currency} balance` : "How the balance is worked out"}</h2>
          <p className="hm-po-sec__note">In {balance.currency}, since their first sale.</p>
        </div>
      </div>
      {below ? (
        <p className="hm-po-warn">
          Fotosho has paid {name} {money(balance.balanceMinor.replace(/^-/, ""), balance.currency)} more than their sales
          after refunds, because a refund went through after a payout. It comes off their next payout.
        </p>
      ) : null}
      {shares ? (
        <figure className="hm-po-bar">
          <div className="hm-po-bar__bar" aria-hidden="true">
            <span className="hm-po-bar__s hm-po-bar__s--paid" style={{ "--w": `${shares.paid}%` } as CSSProperties} />
            <span className="hm-po-bar__s hm-po-bar__s--owed" style={{ "--w": `${shares.owed}%` } as CSSProperties} />
          </div>
          <figcaption>
            <span className="visually-hidden">{name}&apos;s {balance.currency} sales after refunds: </span>
            <ul className="hm-po-bar__keys">
              <li><span className="hm-po-bar__k hm-po-bar__k--paid" aria-hidden="true" /><span>Paid out</span><strong>{money(balance.paidOutMinor, balance.currency)}</strong></li>
              <li><span className="hm-po-bar__k hm-po-bar__k--owed" aria-hidden="true" /><span>Still owed</span><strong>{money(balance.balanceMinor, balance.currency)}</strong></li>
            </ul>
          </figcaption>
        </figure>
      ) : null}
      <dl className="hm-po-bk">
        <div className="hm-po-bk__r">
          <dt><span className="hm-po-bk__op" aria-hidden="true" /><span className="hm-po-bk__l"><span>Runners paid</span><small>Paid orders</small></span></dt>
          <dd>{money(balance.salesMinor, balance.currency)}</dd>
        </div>
        <div className="hm-po-bk__r">
          <dt><span className="hm-po-bk__op" aria-hidden="true">{"−"}</span><span className="hm-po-bk__l"><span>Refunded</span><small>Refunds the payment provider confirmed</small></span></dt>
          <dd>{money(balance.refundedMinor, balance.currency)}</dd>
        </div>
        <div className="hm-po-bk__r">
          <dt><span className="hm-po-bk__op" aria-hidden="true">{"−"}</span><span className="hm-po-bk__l"><span>Paid out</span><small>Every transfer recorded below</small></span></dt>
          <dd>{money(balance.paidOutMinor, balance.currency)}</dd>
        </div>
        <div className={`hm-po-bk__r is-total${below ? " is-neg" : ""}`}>
          <dt><span className="hm-po-bk__op" aria-hidden="true">=</span><span className="hm-po-bk__l"><span>Owed to the organizer</span></span></dt>
          <dd>{money(balance.balanceMinor, balance.currency)}</dd>
        </div>
        <div className="hm-po-bk__r">
          <dt><span className="hm-po-bk__op" aria-hidden="true" /><span className="hm-po-bk__l"><span>Refunds in progress</span><small>Promised back to runners, so held back</small></span></dt>
          <dd>{money(balance.pendingRefundMinor, balance.currency)}</dd>
        </div>
      </dl>
    </section>
  );
}

/**
 * P5-005 / P6-040 (round 35g): runners' payments land in the platform's account; platform admins
 * pay each organizer by bank transfer and record it here. The round 30 balance ledger, seen from
 * fotosho's side. "Record payout" is the page's one lime button. The payment simulation works as
 * before (P5-012).
 */
export default async function AdminPayoutsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const orgs = await load(client.get<Page<AdminOrganization>>("/v1/admin/organizations"));
  const organizationId = parseUuid(params.organizationId);
  // The list shows the first page of organizations; any organization id in the URL still
  // loads, so organizations beyond that page can be paid out.
  const selected = organizationId
    ? { id: organizationId, name: orgs.items.find((org) => org.id === organizationId)?.name ?? organizationId }
    : null;
  const data = selected
    ? await load(client.get<OrganizerPayouts>(`/v1/admin/organizations/${selected.id}/payouts`))
    : null;
  const simulatedRefund = await nextRefund(() => client.get("/v1/admin/payment-simulator/next-refund"));
  const several = (data?.balances.length ?? 0) > 1;
  const only = data?.balances.length === 1 ? data.balances[0] : undefined;
  const last = data ? lastPayout(data.payouts) : null;
  const totals = data ? paidOutTotals(data.balances) : [];
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Organizer payouts"
        lede={<>Runners pay into the platform&apos;s account. Each organizer is owed their paid sales minus confirmed refunds;
          record every bank transfer here so their balance stays right. {FEE_WORDS}</>}
        actions={
          <form className="hm-ad-find" action="/dashboard/admin/payouts" method="get">
            <label className="hm-ad-field">
              <span>Organization</span>
              <select name="organizationId" required defaultValue={selected?.id}>
                {orgs.items.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
              </select>
            </label>
            <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Show</button>
          </form>
        }
      />
      <Flash params={params} />

      {selected && data ? (
        data.balances.length === 0 ? null : (
          <section aria-labelledby="hm-ad-stand-t">
            <h2 id="hm-ad-stand-t" className="visually-hidden">{selected.name} balance</h2>
            <ul className="hm-ad-stand hm-ad-stand--3">
              {data.balances.map((row) => (
                <li key={row.currency} className={`is-key${isBelowZero(row.balanceMinor) ? " is-neg" : ""}`}>
                  <span className="hm-ad-stand__n">{money(row.balanceMinor, row.currency)}</span>
                  <span className="hm-ad-stand__what">{several ? `Owed to ${selected.name} in ${row.currency}` : `Owed to ${selected.name}`}</span>
                  <span className="hm-ad-stand__then">After refunds and payouts</span>
                </li>
              ))}
              {only ? (
                <li>
                  <span className="hm-ad-stand__n">{money(only.pendingRefundMinor, only.currency)}</span>
                  <span className="hm-ad-stand__what">Refunds in progress</span>
                  <span className="hm-ad-stand__then">Promised back to runners, so not available for payout</span>
                </li>
              ) : null}
              <li>
                <span className="hm-ad-stand__n">{last ? money(last.amountMinor, last.currency) : "None yet"}</span>
                <span className="hm-ad-stand__what">Last payout</span>
                <span className="hm-ad-stand__then">{last ? `Paid ${paidOnLabel(last.paidOn)}` : "No payouts yet"}</span>
              </li>
            </ul>
          </section>
        )
      ) : null}

      <div className="hm-ad-rv">
        <div className="hm-ad-rv__main">
          {selected && data ? (
            <>
              {data.balances.length === 0
                ? <p className="hm-ad-empty">No sales yet.</p>
                : data.balances.map((row) => <Ledger key={row.currency} balance={row} name={selected.name} several={several} />)}
              <section className="hm-po-sec" aria-labelledby="hm-ad-payouts">
                <div className="hm-po-sec__head">
                  <div>
                    <h2 id="hm-ad-payouts">Payouts</h2>
                    {data.payouts.length >= PAYOUT_LIST_LIMIT ? <p className="hm-po-sec__note">Showing the latest {PAYOUT_LIST_LIMIT}.</p> : null}
                  </div>
                </div>
                {data.payouts.length === 0 ? (
                  <p className="hm-ad-empty">No payouts yet.</p>
                ) : (
                  <div className="hm-po-pane" tabIndex={0} role="region" aria-label="Payouts, scrolls">
                    <table className="hm-po-tbl">
                      <caption className="visually-hidden">Payouts to {selected.name}, newest first</caption>
                      <thead>
                        <tr><th scope="col">Paid on</th><th scope="col" className="hm-po-num">Amount</th><th scope="col">Transfer reference</th></tr>
                      </thead>
                      <tbody>
                        {data.payouts.map((payout) => (
                          <tr key={payout.id}>
                            <td className="hm-po-tbl__date">{paidOnLabel(payout.paidOn)}</td>
                            <td className="hm-po-num">{money(payout.amountMinor, payout.currency)}</td>
                            <td className="hm-po-tbl__ref" data-l="Reference">{payout.transferReference}</td>
                          </tr>
                        ))}
                      </tbody>
                      {totals.length > 0 ? (
                        <tfoot>
                          <tr>
                            <th scope="row">Paid out in all</th>
                            <td className="hm-po-num">{totals.map((t) => <span key={t.currency} className="hm-po-tbl__total">{money(t.minor, t.currency)}</span>)}</td>
                            <td />
                          </tr>
                        </tfoot>
                      ) : null}
                    </table>
                  </div>
                )}
              </section>
            </>
          ) : <p className="hm-ad-quiet">Choose an organization to see its balance and record a payout.</p>}
        </div>
        <div className="hm-ad-rv__side">
          {selected && data ? (
            <section className="hm-ad-side" id="hm-ad-record" aria-labelledby="hm-ad-record-t">
              <h2 id="hm-ad-record-t">Record a payout</h2>
              {data.balances.length === 0 ? (
                <p className="hm-ad-empty">Nothing to pay out yet.</p>
              ) : (
                <form className="hm-ad-form" action={recordPayout}>
                  <input type="hidden" name="organizationId" value={selected.id} />
                  <label className="hm-ad-field">
                    <span>Currency</span>
                    <select name="currency" required defaultValue={data.balances[0]?.currency}>
                      {data.balances.map((row) => <option key={row.currency} value={row.currency}>{row.currency}</option>)}
                    </select>
                  </label>
                  <label className="hm-ad-field">
                    <span>Amount</span>
                    <input name="amount" required inputMode="decimal" pattern="[0-9,]+(\.[0-9]{1,2})?" placeholder="1500.00" />
                    <span className="hm-ad-hint">
                      In the currency&apos;s main unit with up to two decimals, for example 1500.00. Never more than the
                      balance minus refunds in progress.
                    </span>
                  </label>
                  <label className="hm-ad-field"><span>Paid on</span><input name="paidOn" type="date" required /></label>
                  <label className="hm-ad-field">
                    <span>Transfer reference</span>
                    <input name="transferReference" required maxLength={120} />
                    <span className="hm-ad-hint">The reference on the bank transfer. Never an account number.</span>
                  </label>
                  <div><button type="submit" className="hm-btn hm-btn--primary">Record payout</button></div>
                </form>
              )}
            </section>
          ) : null}
          {simulatedRefund ? (
            <section className="hm-ad-side" aria-labelledby="simulation-title">
              <h2 id="simulation-title">Payment simulation</h2>
              <p className="hm-ad-side__foot">
                This stack runs a pretend PayFast: no money moves. Refund requests are approved by themselves a few
                seconds after an organizer asks. To test a refusal, make the simulation decline the next one. The switch
                covers one refund, in any organization, and is forgotten when the service restarts.
              </p>
              <p>
                The next refund request will be <strong>{simulatedRefund}</strong>.
              </p>
              <form action={setNextRefund}>
                <input type="hidden" name="outcome" value={simulatedRefund === "declined" ? "approved" : "declined"} />
                <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">
                  {simulatedRefund === "declined" ? "Approve the next refund after all" : "Decline the next refund"}
                </button>
              </form>
            </section>
          ) : null}
        </div>
      </div>
    </main>
  );
}
