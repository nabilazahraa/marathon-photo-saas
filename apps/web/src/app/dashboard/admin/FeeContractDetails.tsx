import { statusLabel } from "../../../components/format.ts";
import type { FeeContractState } from "../../../lib/fee-contract.ts";

export function FeeContractLoading() {
  return <p className="card" role="status">Loading saved fee contract…</p>;
}

export function FeeContractDetails({ state }: { state: FeeContractState }) {
  if (state.kind === "initial") {
    return <p className="card">Choose an organization and enter an event id to view its saved fee contract.</p>;
  }
  if (state.kind === "invalid") {
    return <p className="flash error" role="alert">Enter a valid organization and event id.</p>;
  }
  if (state.kind === "empty") {
    return <p className="card" role="status">No saved fee contract was found for this organization and event.</p>;
  }
  if (state.kind !== "found") {
    return <p className="flash error" role="alert">Saved fee contract could not be loaded. Try viewing it again.</p>;
  }
  const c = state.contract;
  return (
    <div className="table-wrap">
      <table>
        <caption>Saved fee contract</caption>
        <tbody>
          <tr><th scope="row">Contract id</th><td>{c.feeContractId}</td></tr>
          <tr><th scope="row">Organization id</th><td>{c.organizationId}</td></tr>
          <tr><th scope="row">Event id</th><td>{c.eventId}</td></tr>
          <tr><th scope="row">Status</th><td><span className="badge">{statusLabel(c.status)}</span></td></tr>
          <tr><th scope="row">Participant tier limit</th><td>{c.participantTierLimit}</td></tr>
          <tr><th scope="row">Registered participants (contract)</th><td>{c.registeredParticipantCount}</td></tr>
          <tr><th scope="row">Fixed fee (minor units)</th><td>{c.fixedFeeMinor}</td></tr>
          <tr><th scope="row">Included unique photos</th><td>{c.includedUniquePhotoCount}</td></tr>
          <tr><th scope="row">Per extra photo (minor units)</th><td>{c.perExtraPhotoMinor}</td></tr>
          <tr><th scope="row">Currency</th><td>{c.currency}</td></tr>
          <tr><th scope="row">Accepted at</th><td>{c.acceptedAt ?? "Not recorded"}</td></tr>
        </tbody>
      </table>
    </div>
  );
}
