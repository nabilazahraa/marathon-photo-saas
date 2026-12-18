import type { ReactNode } from "react";
import { statusLabel } from "../../../components/format.ts";
import type { AdminOverview } from "../../../lib/admin-overview.ts";
import { countGroups, FEE_WORDS, moneyNote, statusTag } from "../../../lib/admin-portal.ts";
import { money } from "../../../lib/org-payouts.ts";

/** A page head: crumb, title, optional lede and actions. */
export function AdminHead({ crumb, title, lede, actions }: {
  crumb: ReactNode; title: string; lede?: ReactNode; actions?: ReactNode;
}) {
  return (
    <div className="hm-ad-head">
      <p className="hm-ad-head__crumb">{crumb}</p>
      <div className="hm-ad-head__row">
        <h1>{title}</h1>
        {actions ? <div className="hm-ad-head__acts">{actions}</div> : null}
      </div>
      {lede ? <p className="hm-ad-head__lede">{lede}</p> : null}
    </div>
  );
}

export function StatusTag({ status }: { status: string }) {
  return <span className={`hm-ad-tag hm-ad-tag--${statusTag(status)}`}>{statusLabel(status)}</span>;
}

/** A section under the heavy rule. */
export function AdminSection({ id, title, note, tools, children }: {
  id: string; title: string; note?: ReactNode; tools?: ReactNode; children: ReactNode;
}) {
  return (
    <section className="hm-ad-sec" aria-labelledby={id}>
      <div className="hm-ad-sec__head">
        <div>
          <h2 id={id}>{title}</h2>
          {note ? <p className="hm-ad-sec__note">{note}</p> : null}
        </div>
        {tools}
      </div>
      {children}
    </section>
  );
}

/** Sales and balances by currency, the API's figures only. An event has no payouts column. */
export function MoneySection({ data, event = false, id }: { data: AdminOverview; event?: boolean; id: string }) {
  return (
    <AdminSection id={id} title="Sales and balances" note={<>{moneyNote(data, event)} {FEE_WORDS}</>}>
      {data.money.length ? (
        <div className="hm-ad-wrap">
          <table className="hm-ad-tbl hm-ad-tbl--money">
            <caption className="visually-hidden">Recorded sales and balances by currency</caption>
            <thead>
              <tr>
                <th scope="col">Currency</th><th scope="col" className="hm-ad-num">Sales</th>
                <th scope="col" className="hm-ad-num">Refunded</th><th scope="col" className="hm-ad-num">Refunds in progress</th>
                {!event && <th scope="col" className="hm-ad-num">Paid out</th>}
                <th scope="col" className="hm-ad-num">{event ? "Sales less refunds" : "Owed to organizers"}</th>
              </tr>
            </thead>
            <tbody>
              {data.money.map((row) => (
                <tr key={row.currency}>
                  <th scope="row">{row.currency}</th>
                  <td className="hm-ad-num">{money(row.salesMinor, row.currency)}</td>
                  <td className="hm-ad-num">{money(row.refundedMinor, row.currency)}</td>
                  <td className="hm-ad-num">{money(row.pendingRefundMinor, row.currency)}</td>
                  {!event && <td className="hm-ad-num">{money(row.paidOutMinor, row.currency)}</td>}
                  <td className="hm-ad-num"><strong>{money(row.balanceMinor, row.currency)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="hm-ad-empty">No recorded platform collections or payouts yet.</p>}
    </AdminSection>
  );
}

/** The counts, grouped. */
export function Counts({ data, scope }: { data: AdminOverview; scope: "platform" | "organization" | "event" }) {
  return (
    <div className="hm-ad-grps">
      {countGroups(data, scope).map((group) => (
        <div className="hm-ad-grp" key={group.title}>
          <h3>{group.title}</h3>
          <dl>
            {group.rows.map(([label, value]) => (
              <div key={label}><dt>{label}</dt><dd>{value.toLocaleString("en-GB")}</dd></div>
            ))}
          </dl>
        </div>
      ))}
    </div>
  );
}
