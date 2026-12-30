import React, { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, prettyDate } from "../components/Ui";
import { BreakGlassRequestForm } from "./BreakGlassPage";

const SAMPLE_INTAKE = `Allergies: No known allergies
Allergies: Peanuts, shellfish
Medications: Metformin 500mg twice daily
Referral: Synthetic Provider 1, expires 2026-02-01
Conditions: Type 2 diabetes; Hypertension`;

export default function IntakesPage({ ctx }) {
  const { identity, tenant, tenantId, asOf, bgToken, logRecordView, config } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [sampleText, setSampleText] = useState(SAMPLE_INTAKE);
  const [sampleResult, setSampleResult] = useState(null);
  const [sampleError, setSampleError] = useState(null);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/intakes/${tenantId}`, { identity, asOf, bgToken })
      .then((d) => {
        if (mounted) {
          setData(d);
          logRecordView("intakes", d.total, { scope: d.role });
        }
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, asOf, bgToken, logRecordView]);

  const runSample = async () => {
    setSampleError(null);
    try {
      setSampleResult(await apiPost("/api/evaluate/intake", { source_text: sampleText, as_of: asOf }, { identity }));
    } catch (e) {
      setSampleError(e);
    }
  };

  const isAdmin = identity.role === "platform_admin";
  const clinical = ["practice_owner", "dietitian", "platform_admin"].includes(identity.role);

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · E1 evidence-first intake review</div>
      <h1>Intake review</h1>
      <p className="page-lead">
        Allergies, medications, referral and conditions are extracted deterministically. Every value carries the
        exact source quote. Missing, conflicting, expired or unsupported values produce REVIEW for the dietitian.
      </p>

      <InfoInfo />
      {isAdmin && !bgToken && (
        <div className="card">
          <SectionTitle sub="A1: platform admin needs break-glass to read intake content.">Break-glass required</SectionTitle>
          <BreakGlassRequestForm ctx={ctx} />
        </div>
      )}
      {error && (
        <>
          <ErrorBox error={error} />
          {isAdmin && <div className="card"><BreakGlassRequestForm ctx={ctx} /></div>}
        </>
      )}
      {!data && !error && <Loading />}

      {data && (
        <>
          {!clinical && (
            <InfoCallout title="Minimum necessary (A2)" tone="info">{data.scope_note}</InfoCallout>
          )}
          <div className="stats-grid">
            <div className="stat-card"><div className="stat-label">Intake forms</div><div className="stat-value">{data.total}</div></div>
            <div className="stat-card stat-warn"><div className="stat-label">Need dietitian review</div><div className="stat-value">{data.needs_review_count}</div></div>
            <div className="stat-card"><div className="stat-label">Demo date</div><div className="stat-value small-value">{asOf}</div></div>
          </div>

          <div className="card">
            <SectionTitle sub="Try the deterministic extractor. Change the text to see missing, conflicting or expired values become REVIEW.">
              Evidence extraction sandbox
            </SectionTitle>
            <label className="form-field">
              <span>Synthetic intake text</span>
              <textarea rows={6} value={sampleText} onChange={(e) => setSampleText(e.target.value)} />
            </label>
            <button className="btn btn-primary" onClick={runSample}>Extract with evidence</button>
            {sampleError && <ErrorBox error={sampleError} />}
            {sampleResult && <ExtractionView extraction={sampleResult} sourceText={sampleText} />}
          </div>

          {data.intakes.map((intake) => (
            <div className="card intake-card" key={intake.id}>
              <div className="list-row">
                <div>
                  <h3 className="card-title">{intake.patient_display_name}</h3>
                  <div className="small muted">
                    {intake.id} · submitted {prettyDate(intake.submitted_on)} · referral expiry {intake.referral_expires_on || "—"}
                  </div>
                </div>
                <StatusChip status={intake.status}>{intake.needs_review ? "REVIEW" : "SUPPORTED"}</StatusChip>
              </div>
              {intake.reasons?.length > 0 && (
                <div className="review-reasons">
                  {intake.reasons.map((r, i) => <div key={i}>• {r}</div>)}
                </div>
              )}
              {clinical && intake.extraction ? (
                <ExtractionView extraction={intake.extraction} sourceText={intake.source_text} />
              ) : (
                <div className="small muted">
                  Intake clinical content, extracted values and source quotes are hidden for this role (A2).
                </div>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

function InfoInfo() {
  return (
    <InfoCallout title="Evidence rule" tone="warning">
      E1: every supported value must carry a <span className="mono">source_quote</span> that is an exact substring
      of the intake text. No inferred value without a quote is accepted.
    </InfoCallout>
  );
}

function ExtractionView({ extraction, sourceText }) {
  const fields = ["allergy", "medication", "referral", "condition"];
  return (
    <div className="extraction-view">
      <div className="list-row">
        <strong>Overall: {extraction.status}</strong>
        <StatusChip status={extraction.status}>{extraction.needs_review ? `${extraction.reasons.length} review reason(s)` : "all supported"}</StatusChip>
      </div>
      <details className="source-details">
        <summary>Source intake text</summary>
        <pre className="source-text">{sourceText}</pre>
      </details>
      {fields.map((field) => {
        const items = extraction.by_field?.[field] || extraction.items?.filter((i) => i.field === field) || [];
        return (
          <div key={field} className="extraction-field">
            <div className="extraction-field-title">{field.toUpperCase()}</div>
            {items.length === 0 ? <div className="small muted">No extracted items.</div> : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Value</th><th>Status</th><th>Source quote (evidence)</th><th>Quote check</th><th>Reason</th></tr></thead>
                  <tbody>
                    {items.map((it, idx) => (
                      <tr key={idx}>
                        <td>{it.value ?? <span className="muted">—</span>}</td>
                        <td><StatusChip status={it.status} /></td>
                        <td>{it.source_quote ? <code className="quote">{it.source_quote}</code> : <span className="muted">no quote</span>}</td>
                        <td>
                          {it.source_quote ? (
                            it.quote_verified ? <StatusChip status="PASS">exact match</StatusChip> : <StatusChip status="FAIL">not in source</StatusChip>
                          ) : (
                            <StatusChip status="REVIEW">missing</StatusChip>
                          )}
                        </td>
                        <td className="small">{it.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
