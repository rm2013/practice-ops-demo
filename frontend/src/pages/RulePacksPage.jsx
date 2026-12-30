import React, { useEffect, useMemo, useState } from "react";
import { apiGet, apiPost } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, shortHash } from "../components/Ui";

export default function RulePacksPage({ ctx }) {
  const { meta, identity, tenant, tenantId, asOf, appendSandbox, setToast, config } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [selectedId, setSelectedId] = useState("");
  const [rulesText, setRulesText] = useState("");
  const [signerId, setSignerId] = useState("");
  const [result, setResult] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/compliance/${tenantId}`, { identity })
      .then((d) => {
        if (!mounted) return;
        setData(d);
        const preferred = d.rule_packs.find((p) => p.status !== "active") || d.rule_packs[0];
        if (preferred) {
          setSelectedId(preferred.id);
          setRulesText(JSON.stringify(preferred.rules, null, 2));
        }
        const owner = meta.users.find((u) => u.tenant_id === tenantId && u.role === "practice_owner");
        const staff = meta.users.find((u) => u.tenant_id === tenantId && u.role === "dietitian");
        setSignerId(identity.role === "platform_admin" ? "admin_morgan" : (owner?.id || staff?.id || ""));
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, meta.users]);

  const selectedPack = useMemo(
    () => data?.rule_packs?.find((p) => p.id === selectedId) || null,
    [data, selectedId]
  );

  const signerCandidates = useMemo(() => {
    const tenantUsers = meta.users.filter((u) => u.tenant_id === tenantId);
    return [...tenantUsers, meta.users.find((u) => u.id === "admin_morgan")].filter(Boolean);
  }, [meta.users, tenantId]);

  const selectPack = (id) => {
    setSelectedId(id);
    setResult(null);
    setActionError(null);
    const p = data.rule_packs.find((x) => x.id === id);
    if (p) setRulesText(JSON.stringify(p.rules, null, 2));
  };

  const parseRules = () => {
    try {
      return JSON.parse(rulesText);
    } catch (e) {
      throw new Error(`Rules JSON is invalid: ${e.message}`);
    }
  };

  const checkActivation = async (signoff) => {
    setActionError(null);
    let rules;
    try {
      rules = parseRules();
    } catch (e) {
      setActionError(e);
      return null;
    }
    const signer = meta.users.find((u) => u.id === signerId);
    const pack = {
      id: selectedPack.id,
      tenant_id: tenantId,
      name: selectedPack.name,
      version: selectedPack.version,
      rules,
      status: selectedPack.status,
      signoff_name: signoff?.name ?? selectedPack.signoff_name,
      signoff_date: signoff?.date ?? selectedPack.signoff_date,
      signoff_hash: signoff?.hash ?? selectedPack.signoff_hash,
    };
    return apiPost("/api/evaluate/rule-pack", {
      pack,
      signer,
      owner_only_signoff: Boolean(data.tenant.owner_only_signoff),
    }, { identity });
  };

  const handleCheck = async () => {
    setBusy(true);
    try {
      const res = await checkActivation(null);
      if (res) setResult(res);
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(false);
    }
  };

  const handleSignAndActivate = async () => {
    setBusy(true);
    setActionError(null);
    try {
      const signer = meta.users.find((u) => u.id === signerId);
      // First get the canonical hash for the (possibly edited) rules.
      const hashRes = await checkActivation({ name: signer?.name, date: asOf, hash: null });
      const currentHash = hashRes?.current_hash;
      const res = await checkActivation({ name: signer?.name, date: asOf, hash: currentHash });
      setResult(res);
      if (res.allowed) {
        await appendSandbox(tenantId, {
          actor_id: signer.id,
          actor_role: signer.role,
          action: "rule_pack.signed_off",
          entity_type: "rule_pack",
          entity_id: selectedPack.id,
          detail: { version: selectedPack.version, signoff_name: signer.name, signoff_date: asOf, version_hash: currentHash },
        });
        await appendSandbox(tenantId, {
          actor_id: signer.id,
          actor_role: signer.role,
          action: "rule_pack.activated",
          entity_type: "rule_pack",
          entity_id: selectedPack.id,
          detail: { version: selectedPack.version, version_hash: currentHash },
        });
        setToast(`Sandbox: ${selectedPack.version} signed off by ${signer.name} and activated.`);
      } else {
        await appendSandbox(tenantId, {
          actor_id: signer?.id || "unknown",
          actor_role: signer?.role || "unknown",
          action: "rule_pack.activation_denied",
          entity_type: "rule_pack",
          entity_id: selectedPack.id,
          detail: { version: selectedPack.version, reason: res.message },
        });
        setToast(`Sandbox: activation blocked — ${res.message}`);
      }
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(false);
    }
  };

  if (error) return <div className="page"><h1>Rule packs</h1><ErrorBox error={error} /></div>;
  if (!data) return <div className="page"><Loading /></div>;

  const editedRulesDiffer = selectedPack && JSON.stringify(parseSafe(rulesText)) !== JSON.stringify(selectedPack.rules);

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · A3 clinical rule packs</div>
      <h1>Rule packs &amp; sign-off</h1>
      <p className="page-lead">
        ManagementCo may propose changes but cannot activate rule packs. Activation requires a dietitian sign-off
        with name, date and the current version hash. Any edit changes the hash and invalidates the sign-off.
      </p>

      <InfoCallout title="A3 · Sign-off gate" tone="warning">
        Allowed signers: tenant practice owner or licensed dietitian. Never ManagementCo. This tenant's
        owner-only sign-off setting is <strong>{data.tenant.owner_only_signoff ? "ON" : "OFF (default)"}</strong>.
        {" "}{config.demo.unapproved_label}.
      </InfoCallout>

      <div className="card">
        <SectionTitle sub="Hashes are SHA-256 over canonical JSON of name + version + rules.">
          Seeded rule packs
        </SectionTitle>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Rule pack</th><th>Version</th><th>Status</th><th>Proposed by</th><th>Sign-off</th><th>Current hash</th><th>Sign-off hash</th><th>Activation check</th></tr>
            </thead>
            <tbody>
              {data.rule_packs.map((p) => (
                <tr key={p.id} className={p.id === selectedId ? "row-selected" : ""}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="small muted mono">{p.id}</div>
                    <button className="btn btn-small" onClick={() => selectPack(p.id)}>Inspect</button>
                  </td>
                  <td>{p.version}</td>
                  <td><StatusChip status={p.status?.toUpperCase()} /></td>
                  <td className="small">{p.proposed_by}<div className="muted">{p.proposed_on}</div></td>
                  <td className="small">
                    {p.signoff_name || <span className="muted">none</span>}
                    <div className="muted">{p.signoff_date || "—"} · {p.signoff_role || "—"}</div>
                  </td>
                  <td className="mono small" title={p.current_hash}>{shortHash(p.current_hash)}</td>
                  <td className="mono small">
                    <div title={p.signoff_hash || ""}>{shortHash(p.signoff_hash)}</div>
                    <StatusChip status={p.signoff_matches ? "VALID" : "FAIL"}>
                      {p.signoff_matches ? "matches" : "invalidated"}
                    </StatusChip>
                  </td>
                  <td>
                    <StatusChip status={p.activation.status} />
                    <div className="small muted">{p.activation.message}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selectedPack && (
        <div className="card">
          <SectionTitle
            sub={`Editing and signing below happens in the sandbox only (no server writes). Selected: ${selectedPack.name} ${selectedPack.version} (${selectedPack.status})`}
          >
            Sandbox: edit rules, check invalidation, sign off &amp; activate
          </SectionTitle>
          <div className="form-grid-2">
            <label className="form-field">
              <span>Rules JSON (edit to invalidate a sign-off)</span>
              <textarea rows={10} className="mono" value={rulesText} onChange={(e) => setRulesText(e.target.value)} />
            </label>
            <div>
              <label className="form-field">
                <span>Signer (dietitian or platform admin for the negative test)</span>
                <select value={signerId} onChange={(e) => { setSignerId(e.target.value); setResult(null); }}>
                  {signerCandidates.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} — {u.role} {u.tenant_id ? `(${u.tenant_id})` : "(ManagementCo)"}
                    </option>
                  ))}
                </select>
              </label>
              {editedRulesDiffer && (
                <InfoCallout title="Unsaved sandbox edit detected" tone="warning">
                  The rules text differs from the stored pack. Its canonical hash is now different, so the
                  existing sign-off hash will no longer match.
                </InfoCallout>
              )}
              <div className="button-row">
                <button className="btn" onClick={handleCheck} disabled={busy}>Check activation with stored sign-off</button>
                <button className="btn btn-primary" onClick={handleSignAndActivate} disabled={busy}>
                  Sign off as selected signer &amp; activate (sandbox)
                </button>
              </div>
              {actionError && <ErrorBox error={actionError} />}
              {result && (
                <div className={`gate-result gate-${result.status?.toLowerCase()}`}>
                  <div className="list-row">
                    <strong>Activation decision</strong>
                    <StatusChip status={result.status} />
                  </div>
                  <div>{result.message}</div>
                  <div className="small mono">current_hash: {result.current_hash}</div>
                  <div className="small muted">{result.plain_english}</div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function parseSafe(text) {
  try { return JSON.parse(text); } catch (e) { return { parse_error: String(e) }; }
}
