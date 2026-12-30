import React, { useEffect, useState } from "react";
import { apiGet } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, prettyDate } from "../components/Ui";

export function BreakGlassRequestForm({ ctx }) {
  const { config, tenant, handleBreakGlassRequest, breakGlass, remainingSeconds } = ctx;
  const [reason, setReason] = useState("");
  const [minutes, setMinutes] = useState(config.break_glass.default_duration_minutes);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const max = config.break_glass.max_duration_minutes;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await handleBreakGlassRequest(reason, Number(minutes));
      setReason("");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (breakGlass && breakGlass.tenantId === tenant.id && remainingSeconds > 0) {
    return (
      <InfoCallout title="Break-glass active" tone="success">
        Access to <strong>{tenant.name}</strong> is active for <strong>{remainingSeconds}s</strong> (until {breakGlass.expiresAt}).
        The owner has been notified and every record view is recorded in the tenant audit chain.
      </InfoCallout>
    );
  }

  return (
    <form className="form" onSubmit={submit}>
      <InfoCallout title="A1 · Break-glass request" tone="warning">
        Platform admin has no access to patient data by default. A reason is mandatory, access is immediate and
        time-limited (max {max} minutes, sample value: {config.demo.unapproved_label}), it is logged, the
        practice owner is notified, and the owner can revoke it.
      </InfoCallout>
      <label className="form-field">
        <span>Reason for access (required)</span>
        <textarea
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={2}
          placeholder="e.g. Investigate a synthetic billing export failure for this tenant"
          required
        />
      </label>
      <label className="form-field form-field-inline">
        <span>Duration (minutes, max {max})</span>
        <input
          type="number"
          min="1"
          max={max}
          value={minutes}
          onChange={(e) => setMinutes(e.target.value)}
        />
      </label>
      {error && <ErrorBox error={error} />}
      <button className="btn btn-primary" type="submit" disabled={busy || reason.trim().length < 3}>
        {busy ? "Requesting…" : "Request break-glass access"}
      </button>
    </form>
  );
}

export default function BreakGlassPage({ ctx }) {
  const { identity, tenant, tenantId, ownerNotification, isOwnerOfTenant, sandboxRequests, handleRevokeBreakGlass, config } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const canSee = ["platform_admin", "practice_owner"].includes(identity.role);

  const load = () => {
    if (!canSee) return;
    setError(null);
    apiGet(`/api/break-glass/${tenantId}`, { identity })
      .then(setData)
      .catch(setError);
  };

  useEffect(() => {
    setData(null);
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenantId, identity.id, sandboxRequests.length]);

  if (!canSee) {
    return (
      <div className="page">
        <div className="page-kicker">{tenant.name}</div>
        <h1>Break-glass requests</h1>
        <ErrorBox error={{
          message: "Break-glass requests are visible to platform admin and the practice owner only.",
          data: { reason: "role_denied" },
        }} />
      </div>
    );
  }

  const mergedRequests = [
    ...sandboxRequests.filter((r) => r.tenant_id === tenantId),
    ...(data?.requests || []),
  ];

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · A1 access control</div>
      <h1>Break-glass requests</h1>
      <p className="page-lead">
        Platform admin access to patient data requires a break-glass request with a reason, is time-limited,
        is logged, and is visible to the practice owner.
      </p>

      {identity.role === "platform_admin" && (
        <div className="card">
          <SectionTitle sub="Sandbox request · no server writes · resets on reload">Request break-glass</SectionTitle>
          <BreakGlassRequestForm ctx={ctx} />
        </div>
      )}

      {isOwnerOfTenant && ownerNotification && (
        <InfoCallout title="Owner notification (sandbox)" tone={ownerNotification.revoked ? "info" : "warning"}>
          <div>{ownerNotification.message}</div>
          <div className="small">Expires {ownerNotification.expiresAt}</div>
          {!ownerNotification.revoked ? (
            <button className="btn btn-danger btn-small" onClick={() => handleRevokeBreakGlass(tenantId)}>
              Revoke break-glass
            </button>
          ) : (
            <StatusChip status="BLOCKED">revoked</StatusChip>
          )}
        </InfoCallout>
      )}

      {error && <ErrorBox error={error} onRetry={load} />}
      {!data && !error && <Loading />}

      {data && (
        <>
          <div className="grid-2">
            <div className="card">
              <SectionTitle sub={`Max duration ${data.max_duration_minutes} minutes · default ${data.default_duration_minutes} minutes (${config.demo.unapproved_label})`}>
                Break-glass requests
              </SectionTitle>
              {mergedRequests.length === 0 ? <div className="empty">No break-glass requests.</div> : (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Created</th><th>Admin</th><th>Reason</th><th>Expires</th><th>Status</th></tr></thead>
                    <tbody>
                      {mergedRequests.map((r) => (
                        <tr key={r.id}>
                          <td className="mono small">{prettyDate(r.created_at)}</td>
                          <td>{r.admin_name || r.admin_id}</td>
                          <td>{r.reason}</td>
                          <td className="mono small">{prettyDate(r.expires_at)}</td>
                          <td>
                            <StatusChip status={r.status === "active" ? "ACTIVE" : r.status.toUpperCase()}>
                              {r.status}{r.sandbox ? " (sandbox)" : " (seeded)"}
                            </StatusChip>
                            {r.revoked_by && <div className="small muted">revoked by {r.revoked_by} at {prettyDate(r.revoked_at)}</div>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div className="card">
              <SectionTitle sub="Matched events from this tenant's hash-chained audit log.">Break-glass audit trail</SectionTitle>
              {data.audit_events.length === 0 ? <div className="empty">No break-glass audit events.</div> : (
                <ul className="list">
                  {data.audit_events.map((e) => (
                    <li key={`${e.seq}-${e.entry_hash}`}>
                      <div className="list-row">
                        <strong className="mono">{e.action}</strong>
                        <span className="small muted">seq {e.seq}</span>
                      </div>
                      <div className="small">{prettyDate(e.timestamp)} · {e.actor_id} ({e.actor_role})</div>
                      <div className="small muted">{JSON.stringify(e.detail)}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
          <InfoCallout title="Owner visibility" tone="info">
            {data.owner_notification_note}
          </InfoCallout>
        </>
      )}
    </div>
  );
}
