import type { CSSProperties } from "react";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import {
  PAYOUT_LIST_LIMIT,
  barShares,
  isBelowZero,
  lastPayout,
  money,
  owedNote,
  paidOnLabel,
  paidOutTotals,
} from "../../../../../../lib/org-payouts.ts";
import type { Balance, OrganizerPayouts, Payout } from "../../../../../../lib/payouts.ts";
import { FEE_PERCENT } from "../../../../../../lib/pricing.ts";
import { load, requireOrg } from "../../../../../../server/staff.ts";
import "./payouts.css";

/** One currency's balance, as the API adds it up: sales, minus confirmed refunds, minus payouts. */
function BalanceSection({ balance, several }: { balance: Balance; several: boolean }) {
  const below = isBelowZero(balance.balanceMinor);
  const shares = barShares(balance);
  const id = `hm-po-bal-${balance.currency}`;
  return (
    <section className="hm-po-sec" aria-labelledby={id}>
      <div className="hm-po-sec__head">
        <div>
          <h2 id={id}>{several ? `Your ${balance.currency} balance` : "How your balance adds up"}</h2>
          <p className="hm-po-sec__note">All your events together, since your first sale. In {balance.currency}.</p>
        </div>
      </div>
      {below ? (
        <p className="hm-po-warn">
          Fotosho has paid you {money(balance.balanceMinor.replace(/^-/, ""), balance.currency)} more than your sales
          after refunds, because a refund went through after a payout. It comes off your next payout.
        </p>
      ) : null}
      {shares ? (
        <figure className="hm-po-bar">
          <div className="hm-po-bar__bar" aria-hidden="true">
            <span className="hm-po-bar__s hm-po-bar__s--paid" style={{ "--w": `${shares.paid}%` } as CSSProperties} />
            <span className="hm-po-bar__s hm-po-bar__s--owed" style={{ "--w": `${shares.owed}%` } as CSSProperties} />
          </div>
          <figcaption>
            <span className="visually-hidden">Your {balance.currency} sales after refunds: </span>
            <ul className="hm-po-bar__keys">
              <li><span className="hm-po-bar__k hm-po-bar__k--paid" aria-hidden="true" /><span>Paid out to you</span><strong>{money(balance.paidOutMinor, balance.currency)}</strong></li>
              <li><span className="hm-po-bar__k hm-po-bar__k--owed" aria-hidden="true" /><span>Still owed to you</span><strong>{money(balance.balanceMinor, balance.currency)}</strong></li>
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
          <dt><span className="hm-po-bk__op" aria-hidden="true">{"−"}</span><span className="hm-po-bk__l"><span>Paid out to you</span><small>Every transfer below</small></span></dt>
          <dd>{money(balance.paidOutMinor, balance.currency)}</dd>
        </div>
        <div className={`hm-po-bk__r is-total${below ? " is-neg" : ""}`}>
          <dt><span className="hm-po-bk__op" aria-hidden="true">=</span><span className="hm-po-bk__l"><span>Owed to you</span></span></dt>
          <dd>{money(balance.balanceMinor, balance.currency)}</dd>
        </div>
        <div className="hm-po-bk__r">
          <dt><span className="hm-po-bk__op" aria-hidden="true" /><span className="hm-po-bk__l"><span>Refunds in progress</span><small>Promised back to runners, so not available for payout</small></span></dt>
          <dd>{money(balance.pendingRefundMinor, balance.currency)}</dd>
        </div>
      </dl>
    </section>
  );
}

function PayoutsSection({ data, orgName }: { data: OrganizerPayouts; orgName: string }) {
  const totals = paidOutTotals(data.balances);
  return (
    <section className="hm-po-sec" aria-labelledby="hm-po-list">
      <div className="hm-po-sec__head">
        <div>
          <h2 id="hm-po-list">Payouts to you</h2>
          <p className="hm-po-sec__note">
            Newest first. Check each bank reference against your statement.
            {data.payouts.length >= PAYOUT_LIST_LIMIT ? ` Showing the latest ${PAYOUT_LIST_LIMIT}.` : ""}
          </p>
        </div>
      </div>
      {data.payouts.length === 0 ? (
        <div className="hm-po-none">
          <h3>No payouts yet</h3>
          <p>Fotosho pays by bank transfer and records each payout here with the bank’s reference.</p>
        </div>
      ) : (
        <div className="hm-po-pane" tabIndex={0} role="region" aria-label="Payouts, scrolls">
          <table className="hm-po-tbl">
            <caption className="visually-hidden">Payouts to {orgName}, newest first</caption>
            <thead>
              <tr><th scope="col">Paid on</th><th scope="col" className="hm-po-num">Amount</th><th scope="col">Reference</th></tr>
            </thead>
            <tbody>
              {data.payouts.map((payout: Payout) => (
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
                  <td className="hm-po-num">
                    {totals.map((total) => <span key={total.currency} className="hm-po-tbl__total">{money(total.minor, total.currency)}</span>)}
                  </td>
                  <td />
                </tr>
              </tfoot>
            ) : null}
          </table>
        </div>
      )}
    </section>
  );
}

/**
 * P5-005 / P6-034 (round 30): what Fotosho owes the organization and the payouts it has made.
 * Owners, admins and billing members only. Display only: every figure is one the API returns,
 * in its own currency, before fotosho's fee (owner decision, 22 December 2026: the fee is taken
 * off payouts). No fee amount is worked out here; the backend does not compute one yet.
 */
export default async function PayoutsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId, "billing");
  const data = await load(client.get<OrganizerPayouts>(`/v1/organizer/organizations/${org.id}/payouts`));
  const several = data.balances.length > 1;
  const only = data.balances.length === 1 ? data.balances[0] : undefined;
  const last = lastPayout(data.payouts);
  const nothing = data.balances.length === 0 && data.payouts.length === 0;

  return (
    <div className="hm hm-po">
      <div className="hm-po-head">
        <p className="hm-po-head__crumb">{org.name}</p>
        <h1>Payouts</h1>
        <p className="hm-po-head__lede">
          What fotosho owes {org.name} before its fee, and every transfer made so far. Runners pay fotosho, and
          fotosho takes its {FEE_PERCENT}% fee off when it pays you.
        </p>
      </div>
      <Flash params={await searchParams} />

      {nothing ? (
        <div className="hm-state">
          <h2>No sales yet</h2>
          <p>Your balance appears here after the first runner pays. Turn selling on from an event’s Sales page.</p>
        </div>
      ) : (
        <>
          <section aria-labelledby="hm-po-stand">
            <h2 id="hm-po-stand" className="visually-hidden">Where your money stands</h2>
            <ul className="hm-po-stand">
              {data.balances.map((balance) => (
                <li key={balance.currency} className={`is-key${isBelowZero(balance.balanceMinor) ? " is-neg" : ""}`}>
                  <span className="hm-po-stand__n">{money(balance.balanceMinor, balance.currency)}</span>
                  <span className="hm-po-stand__what">{several ? `Owed to you in ${balance.currency}` : "Owed to you"}</span>
                  <span className="hm-po-stand__then">{owedNote(balance)}</span>
                </li>
              ))}
              {only ? (
                <li>
                  <span className="hm-po-stand__n">{money(only.pendingRefundMinor, only.currency)}</span>
                  <span className="hm-po-stand__what">Refunds in progress</span>
                  <span className="hm-po-stand__then">Promised back to runners, so not available for payout</span>
                </li>
              ) : null}
              <li>
                <span className="hm-po-stand__n">{last ? money(last.amountMinor, last.currency) : "None yet"}</span>
                <span className="hm-po-stand__what">Last payout</span>
                <span className="hm-po-stand__then">{last ? `Paid ${paidOnLabel(last.paidOn)}` : "No payouts yet"}</span>
              </li>
            </ul>
          </section>

          <div className="hm-po-rv">
            <div className="hm-po-rv__main">
              {data.balances.map((balance) => <BalanceSection key={balance.currency} balance={balance} several={several} />)}
              <PayoutsSection data={data} orgName={org.name} />
            </div>
            <div className="hm-po-rv__side">
              <section className="hm-po-side" aria-labelledby="hm-po-how">
                <h2 id="hm-po-how">How payouts work</h2>
                <dl className="hm-po-key">
                  <div><dt>Who collects</dt><dd>Runners pay fotosho, and every sale is yours.</dd></div>
                  <div><dt>How you’re paid</dt><dd>By bank transfer. Fotosho records each one here with the bank’s reference.</dd></div>
                  <div><dt>Refunds</dt><dd>One in progress is held back. One that goes through after a payout comes off the next.</dd></div>
                  <div><dt>Fotosho’s fee</dt><dd>{FEE_PERCENT}% of each sale, taken off when fotosho pays you. The amounts on this page are before the fee.</dd></div>
                  <div><dt>Who sees this</dt><dd>Owners, admins and billing members.</dd></div>
                </dl>
              </section>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
