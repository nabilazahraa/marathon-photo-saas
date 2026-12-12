import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { formatMinor } from "../../../../../../components/format.ts";
import { OrgHeader } from "../../../../../../components/OrgHeader.tsx";
import { formatSignedMinor, type OrganizerPayouts } from "../../../../../../lib/payouts.ts";
import { load, requireOrg } from "../../../../../../server/staff.ts";

/** P5-005: what Marathon Photo owes the organization and the payouts it has made. Owners,
 * admins and billing members only. */
export default async function PayoutsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId, "billing");
  const data = await load(client.get<OrganizerPayouts>(`/v1/organizer/organizations/${org.id}/payouts`));
  return (
    <>
      <OrgHeader org={org} title="Payouts" />
      <Flash params={await searchParams} />
      <h2 style={{ marginTop: 0 }}>Balance</h2>
      <p className="section-note">
        Runners pay Marathon Photo. Every sale is yours: your balance is paid sales minus refunds the payment
        provider confirmed, minus what we have already paid you. Platform photo fees are invoiced separately.
      </p>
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
              <th scope="col">Balance owed to you</th>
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
  );
}
