import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { formatMinor } from "../../../../components/format.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { formatSignedMinor, type OrganizerPayouts } from "../../../../lib/payouts.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { recordPayout } from "./actions.ts";

/** P5-005: runners' payments land in the platform's account; platform admins pay each
 * organizer by bank transfer and record it here. */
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
  return (
    <main id="main-content">
      <div className="page-head">
        <h1>Organizer payouts</h1>
        <Link className="button button-outline" href="/dashboard/admin">Platform admin</Link>
      </div>
      <Flash params={params} />
      <p className="section-note">
        Runners pay into the platform&apos;s account. Each organizer is owed their paid sales minus confirmed refunds;
        record every bank transfer here so their balance stays right. Platform photo fees are invoiced separately.
      </p>
      <form className="field-row" action="/dashboard/admin/payouts" method="get">
        <label>
          Organization
          <select name="organizationId" required defaultValue={selected?.id}>
            {orgs.items.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
          </select>
        </label>
        <button type="submit" className="secondary">Show</button>
      </form>

      {selected && data ? (
        <>
          <h2>{selected.name}: balance</h2>
          {data.balances.length === 0 ? (
            <p className="muted">No sales yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th scope="col">Currency</th>
                  <th scope="col">Sales</th>
                  <th scope="col">Refunded</th>
                  <th scope="col">Paid out</th>
                  <th scope="col">Owed to organizer</th>
                  <th scope="col">Refunds in progress</th>
                </tr>
              </thead>
              <tbody>
                {data.balances.map((row) => (
                  <tr key={row.currency}>
                    <td>{row.currency}</td>
                    <td>{formatMinor(row.salesMinor, row.currency)}</td>
                    <td>{formatMinor(row.refundedMinor, row.currency)}</td>
                    <td>{formatMinor(row.paidOutMinor, row.currency)}</td>
                    <td><strong>{formatSignedMinor(row.balanceMinor, row.currency)}</strong></td>
                    <td>{formatMinor(row.pendingRefundMinor, row.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <h2>Record a payout</h2>
          {data.balances.length === 0 ? (
            <p className="muted">Nothing to pay out yet.</p>
          ) : (
          <form className="stack" action={recordPayout} style={{ maxWidth: 480 }}>
            <input type="hidden" name="organizationId" value={selected.id} />
            <label>
              Currency
              <select name="currency" required defaultValue={data.balances[0]?.currency}>
                {data.balances.map((row) => <option key={row.currency} value={row.currency}>{row.currency}</option>)}
              </select>
            </label>
            <label>
              Amount
              <input name="amount" required inputMode="decimal" pattern="[0-9,]+(\.[0-9]{1,2})?" placeholder="1500.00" />
              <span className="hint">
                In the currency&apos;s main unit with up to two decimals, for example 1500.00. Never more than the
                balance minus refunds in progress.
              </span>
            </label>
            <label>Paid on<input name="paidOn" type="date" required /></label>
            <label>
              Transfer reference
              <input name="transferReference" required maxLength={120} />
              <span className="hint">The reference on the bank transfer. Never an account number.</span>
            </label>
            <button type="submit">Record payout</button>
          </form>
          )}

          <h2>Payouts</h2>
          {data.payouts.length === 0 ? (
            <p className="muted">No payouts yet.</p>
          ) : (
            <table>
              <thead>
                <tr><th scope="col">Paid on</th><th scope="col">Amount</th><th scope="col">Transfer reference</th></tr>
              </thead>
              <tbody>
                {data.payouts.map((payout) => (
                  <tr key={payout.id}>
                    <td>{payout.paidOn}</td>
                    <td>{formatMinor(payout.amountMinor, payout.currency)}</td>
                    <td style={{ overflowWrap: "anywhere" }}>{payout.transferReference}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      ) : null}
    </main>
  );
}
