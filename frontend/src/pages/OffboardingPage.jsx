import React, { useEffect, useState } from "react";
import { apiGet } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, shortHash } from "../components/Ui";
import { BreakGlassRequestForm } from "./BreakGlassPage";

export default function OffboardingPage({ ctx }) {
  const { identity, tenant, tenantId, asOf, bgToken, appendSandbox, sandboxEvents, config, setToast } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [completed, setCompleted] = useState({});
  const [exported, setExported] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/offboarding/${tenantId}`, { identity, asOf, bgToken })
      .then((d) => { if (mounted) setData(d); })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, asOf, bgToken]);

  const exportData = async () => {
    setBusy(true);
    try {
      const payload = await apiGet(`/api/export/${tenantId}`, { identity, asOf, bgToken });
      setExported(payload);
      const entry = await appendSandbox(tenantId, {
        actor_id: identity.id, actor_role: identity.role,
        action: "tenant.exported", entity_type: "tenant", entity_id: tenantId,
        detail: {
          export_format: payload.export_format,
          counts: {
            patients: payload.patients?.length, messages: payload.messages?.length,
            intake_forms: payload.intake_forms?.length, rule_packs: payload.rule_packs?.length,
            audit_events: payload.audit_events?.length,
          },
          audit_chain_valid: payload.audit_chain?.valid,
        },
      });
      setCompleted((prev) => ({ ...prev, export: entry }));
      setToast(`Tenant export created (${payload.patients?.length} patients) and audited.`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const downloadExport = () => {
    if (!exported) return;
    const blob = new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `practice-ops-demo-export-${tenantId}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const revokeAccess = async () => {
    setBusy(true);
    try {
      const entry = await appendSandbox(tenantId, {
        actor_id: identity.id, actor_role: identity.role,
        action: "offboarding.access_revoked", entity_type: "tenant", entity_id: tenantId,
        detail: {
          revoked_user_ids: data.users.map((u) => u.id),
          break_glass_revoked: Boolean(ctx.breakGlass && ctx.breakGlass.tenantId === tenantId),
          note: "Sandbox demonstration only; no server accounts are changed.",
        },
      });
      setCompleted((prev) => ({ ...prev, revoke_access: entry }));
      setToast("Access revocation step recorded in the sandbox audit chain.");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const acknowledgeRetention = async () => {
    setBusy(true);
    try {
      const entry = await appendSandbox(tenantId, {
        actor_id: identity.id, actor_role: identity.role,
        action: "offboarding.retention_note_acknowledged", entity_type: "tenant", entity_id: tenantId,
        detail: { retention_note: data.retention_note },
      });
      setCompleted((prev) => ({ ...prev, retention_note: entry }));
      setToast("Retention note acknowledged and recorded in the sandbox audit chain.");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  if (error && !data) {
    return (
      <div className="page">
        <div className="page-kicker">{tenant.name} · A4 tenant ownership</div>
        <h1>Offboarding wizard</h1>
        <ErrorBox error={error} />
        {identity.role === "platform_admin" && (
          <div className="card"><SectionTitle>Break-glass required</SectionTitle><BreakGlassRequestForm ctx={ctx} /></div>
        )}
      </div>
    );
  }
  if (!data) return <div className="page"><Loading /></div>;

  const sandboxForTenant = sandboxEvents[tenantId] || [];
  const allDone = completed.export && completed.revoke_access && completed.retention_note;

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · A4 tenant ownership</div>
      <h1>Termination / offboarding wizard</h1>
      <p className="page-lead">
        Each tenant owns its data. The wizard performs: export, access revocation, retention note. Every step is
        appended to the tenant's hash-chained audit log.
      </p>

      <InfoCallout title="Sandbox session: resets on reload" tone="info">
        In the public read-only demo these steps are simulated in your browser; the API has no write endpoints.
        The chain verification on the Audit log page covers both persisted and sandbox entries.
      </InfoCallout>

      <div className="stats-grid">
        {Object.entries(data.counts).map(([k, v]) => (
          <div className="stat-card" key={k}>
            <div className="stat-label">{k.replace("_", " ")}</div>
            <div className="stat-value">{v}</div>
          </div>
        ))}
      </div>

      <div className="card">
        <SectionTitle sub="Each step appends an audit event and returns its hash.">Wizard steps</SectionTitle>
        <div className="wizard-step">
          <div>
            <h3 className="card-title">{data.steps[0].title}</h3>
            <p className="small muted">{data.steps[0].description}</p>
            {completed.export && (
              <div className="small">
                Completed · audit seq {completed.export.seq} · hash <span className="mono">{shortHash(completed.export.entry_hash)}</span>
              </div>
            )}
          </div>
          <div className="button-row">
            <button className="btn btn-primary" onClick={exportData} disabled={busy}>Export tenant data</button>
            {exported && <button className="btn" onClick={downloadExport}>Download JSON</button>}
          </div>
        </div>

        <div className="wizard-step">
          <div>
            <h3 className="card-title">{data.steps[1].title}</h3>
            <p className="small muted">{data.steps[1].description}</p>
            <div className="small muted">Users in tenant: {data.users.map((u) => u.name).join(", ")}</div>
            {completed.revoke_access && (
              <div className="small">
                Completed · audit seq {completed.revoke_access.seq} · hash <span className="mono">{shortHash(completed.revoke_access.entry_hash)}</span>
              </div>
            )}
          </div>
          <button className="btn btn-primary" onClick={revokeAccess} disabled={busy}>Revoke access</button>
        </div>

        <div className="wizard-step">
          <div>
            <h3 className="card-title">{data.steps[2].title}</h3>
            <p className="small muted">{data.steps[2].description}</p>
            <div className="retention-note">
              <strong>Retention note:</strong> {data.retention_note}
            </div>
            {completed.retention_note && (
              <div className="small">
                Completed · audit seq {completed.retention_note.seq} · hash <span className="mono">{shortHash(completed.retention_note.entry_hash)}</span>
              </div>
            )}
          </div>
          <button className="btn btn-primary" onClick={acknowledgeRetention} disabled={busy}>Acknowledge retention note</button>
        </div>

        <div className="list-row" style={{ marginTop: 12 }}>
          <strong>Offboarding status</strong>
          <StatusChip status={allDone ? "PASS" : "PENDING"}>{allDone ? "All steps recorded" : "Incomplete"}</StatusChip>
        </div>
      </div>

      {exported && (
        <div className="card">
          <SectionTitle sub={`Contains ${exported.patients.length} synthetic patients, ${exported.messages.length} messages, ${exported.intake_forms.length} intakes and ${exported.audit_events.length} audit events.`}>
            Export preview (synthetic)
          </SectionTitle>
          <pre className="json-block" style={{ maxHeight: 320, overflow: "auto" }}>
            {JSON.stringify({
              export_format: exported.export_format,
              synthetic: exported.synthetic,
              banner: exported.banner,
              exported_as_of: exported.exported_as_of,
              exported_by: exported.exported_by,
              tenant: exported.tenant,
              counts: Object.fromEntries(Object.entries(exported).filter(([k, v]) => Array.isArray(v)).map(([k, v]) => [k, v.length])),
              audit_chain: exported.audit_chain,
            }, null, 2)}
          </pre>
        </div>
      )}

      <div className="card">
        <SectionTitle sub="Audit events recorded for this tenant in this sandbox session.">Sandbox audit events</SectionTitle>
        {sandboxForTenant.length === 0 ? <div className="empty">No sandbox events yet.</div> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Seq</th><th>Action</th><th>Hash</th><th>Detail</th></tr></thead>
              <tbody>
                {sandboxForTenant.slice(-10).map((e) => (
                  <tr key={e.seq}>
                    <td className="mono">{e.seq}</td>
                    <td className="mono small">{e.action}</td>
                    <td className="mono small" title={e.entry_hash}>{shortHash(e.entry_hash)}</td>
                    <td className="small muted">{JSON.stringify(e.detail).slice(0, 180)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
