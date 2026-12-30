import React, { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, prettyDate } from "../components/Ui";

export default function CompliancePage({ ctx }) {
  const { identity, tenant, tenantId, config, appendSandbox, setToast } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [permission, setPermission] = useState(false);
  const [deidentified, setDeidentified] = useState(false);
  const [gateResult, setGateResult] = useState(null);
  const [gateError, setGateError] = useState(null);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/compliance/${tenantId}`, { identity })
      .then((d) => {
        if (!mounted) return;
        setData(d);
        setPermission(d.data_use.data_use_permission);
        setDeidentified(d.data_use.deidentified_default);
        setGateResult(d.data_use.live_attempt);
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId]);

  const runGate = async () => {
    setGateError(null);
    try {
      const res = await apiPost("/api/evaluate/data-use-gate", {
        purpose: "model_improvement",
        data_use_permission: permission,
        deidentified,
      }, { identity });
      setGateResult(res);
      await appendSandbox(tenantId, {
        actor_id: identity.id,
        actor_role: identity.role,
        action: "data_use_gate.checked",
        entity_type: "tenant",
        entity_id: tenantId,
        detail: {
          purpose: "model_improvement",
          data_use_permission: permission,
          deidentified,
          result: res.status,
          reason: res.message,
        },
      });
      setToast(`Data-use gate: ${res.status}`);
    } catch (e) {
      setGateError(e);
    }
  };

  if (error) return <div className="page"><h1>Compliance</h1><ErrorBox error={error} /></div>;
  if (!data) return <div className="page"><Loading /></div>;

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · A3 / A5 / A6</div>
      <h1>Compliance &amp; BAAs</h1>
      <p className="page-lead">
        Tenant BAA with ManagementCo, per-tenant vendor BAAs for cloud, texting, video and AI tool, and the
        data-use gate for model evaluation/improvement.
      </p>

      <InfoCallout title="Sample values — not a compliance claim" tone="warning">
        Updated-terms compliance date: <strong>{data.updated_terms_date}</strong>.
        {` ${data.unapproved_label}`}. BAAs signed before the updated-terms date are flagged as outdated and blocked.
      </InfoCallout>

      <div className="grid-2">
        <div className="card">
          <SectionTitle sub="Each practice is the covered entity; ManagementCo is a business associate.">
            Tenant BAA with ManagementCo (A5)
          </SectionTitle>
          <div className="kv-row"><span>Tenant</span><strong>{data.tenant.name}</strong></div>
          <div className="kv-row"><span>BAA status</span><StatusChip status={data.tenant_baa.status} /></div>
          <div className="kv-row"><span>Signed on</span><span>{data.tenant_baa.signed_on || "—"}</span></div>
          <div className="kv-row">
            <span>Effect</span>
            <span>{data.tenant_baa.status === "signed" ? "Vendor features evaluated per vendor BAA." : "All vendor features blocked until a BAA is signed."}</span>
          </div>
        </div>

        <div className="card">
          <SectionTitle sub="Tenant ownership and permissions">Tenant settings</SectionTitle>
          <div className="kv-row"><span>Owner-only rule-pack sign-off</span><StatusChip status={data.tenant_permissions.owner_only_signoff ? "PASS" : "NOT_APPLICABLE"}>{data.tenant_permissions.owner_only_signoff ? "ON" : "OFF (default)"}</StatusChip></div>
          <div className="kv-row"><span>Data-use permission flag</span><StatusChip status={data.tenant_permissions.data_use_permission ? "PASS" : "BLOCKED"}>{data.tenant_permissions.data_use_permission ? "SET" : "NOT SET"}</StatusChip></div>
          <div className="kv-row"><span>Dataset marked de-identified</span><StatusChip status={data.tenant_permissions.deidentified_default ? "PASS" : "BLOCKED"}>{data.tenant_permissions.deidentified_default ? "YES" : "NO"}</StatusChip></div>
          <div className="small muted">Rule packs: {data.rule_packs.length} · Active: {data.rule_packs.filter((p) => p.status === "active").length}</div>
        </div>
      </div>

      <div className="card">
        <SectionTitle sub="A feature that sends patient data to a vendor without a signed BAA is blocked, with the reason shown.">
          Vendor / BAA gate (A5)
        </SectionTitle>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Vendor</th><th>Category</th><th>Feature</th><th>BAA state</th><th>Signed on</th><th>Gate result</th><th>Reason</th></tr>
            </thead>
            <tbody>
              {data.vendors.map((v) => (
                <tr key={v.vendor.id}>
                  <td><strong>{v.vendor.name}</strong><div className="small muted">{v.vendor.notes}</div></td>
                  <td>{v.vendor.category}</td>
                  <td>{v.vendor.feature_name}</td>
                  <td>
                    <StatusChip status={v.baa_state}>{v.baa_state_label}</StatusChip>
                  </td>
                  <td className="mono small">{v.baa.signed_on || "—"}</td>
                  <td><StatusChip status={v.gate.status} /></td>
                  <td className="small">{v.gate.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <SectionTitle sub="A6: no tenant data may be used for model evaluation or improvement unless the tenant permission flag is set AND the data is marked de-identified.">
          Data-use gate (A6) — sandbox attempt
        </SectionTitle>
        <div className="gate-form">
          <label className="checkbox-label">
            <input type="checkbox" checked={permission} onChange={(e) => setPermission(e.target.checked)} />
            Tenant data-use permission flag is set
          </label>
          <label className="checkbox-label">
            <input type="checkbox" checked={deidentified} onChange={(e) => setDeidentified(e.target.checked)} />
            Dataset is marked de-identified
          </label>
          <button className="btn btn-primary" onClick={runGate}>Attempt model improvement</button>
        </div>
        {gateError && <ErrorBox error={gateError} />}
        {gateResult && (
          <div className={`gate-result gate-${gateResult.status?.toLowerCase()}`}>
            <div className="list-row">
              <strong>Purpose: model_improvement</strong>
              <StatusChip status={gateResult.status} />
            </div>
            <div>{gateResult.message}</div>
            <div className="small muted">{gateResult.plain_english}</div>
            <div className="small mono">rule_id: {gateResult.rule_id} · config_label: {gateResult.config_label}</div>
          </div>
        )}
        <InfoCallout title="Synthetic data only: no PHI" tone="info">
          The demo contains no real patient data. The gate is still shown blocking attempts on non-permitted data.
        </InfoCallout>
        <h4 className="subhead">Seeded blocked attempts</h4>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Attempted</th><th>Purpose</th><th>Dataset</th><th>De-identified</th><th>Outcome</th><th>Reason</th></tr></thead>
            <tbody>
              {data.data_use.attempts.map((a) => (
                <tr key={a.id}>
                  <td className="mono small">{prettyDate(a.attempted_at)}</td>
                  <td>{a.purpose}</td>
                  <td>{a.dataset_label}</td>
                  <td>{a.deidentified ? "yes" : "no"}</td>
                  <td><StatusChip status={a.outcome} /></td>
                  <td className="small">{a.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <SectionTitle sub="Rule packs are proposed by ManagementCo but can only be activated by a dietitian's sign-off.">
          Sign-off overview (A3)
        </SectionTitle>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Rule pack</th><th>Version</th><th>Status</th><th>Sign-off</th><th>Hash match</th><th>Activation</th></tr></thead>
            <tbody>
              {data.rule_packs.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.name}</strong><div className="small muted mono">{p.id}</div></td>
                  <td>{p.version}</td>
                  <td><StatusChip status={p.status?.toUpperCase()} /></td>
                  <td className="small">{p.signoff_name || "none"}<div className="muted">{p.signoff_date || "—"} · {p.signoff_role || "—"}</div></td>
                  <td><StatusChip status={p.signoff_matches ? "VALID" : "FAIL"}>{p.signoff_matches ? "matches" : "invalidated"}</StatusChip></td>
                  <td><StatusChip status={p.activation.status} /><div className="small muted">{p.activation.message}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
