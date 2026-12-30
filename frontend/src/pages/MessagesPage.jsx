import React, { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, prettyDate } from "../components/Ui";
import { BreakGlassRequestForm } from "./BreakGlassPage";

export default function MessagesPage({ ctx }) {
  const { identity, tenant, tenantId, asOf, bgToken, logRecordView, config } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState("all");
  const [testBody, setTestBody] = useState("I have chess pain and my insilin ran out, should I double it?");
  const [testResult, setTestResult] = useState(null);
  const [testError, setTestError] = useState(null);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/messages/${tenantId}`, { identity, asOf, bgToken })
      .then((d) => {
        if (mounted) {
          setData(d);
          logRecordView("messages", d.shown, { scope: d.role });
        }
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, asOf, bgToken, logRecordView]);

  const runClassifier = async () => {
    setTestError(null);
    try {
      setTestResult(await apiPost("/api/evaluate/triage", { body: testBody }, { identity }));
    } catch (e) {
      setTestError(e);
    }
  };

  const isAdmin = identity.role === "platform_admin";
  const filtered = data?.messages?.filter((m) => {
    if (filter === "red") return m.triage?.red_flag;
    if (filter === "unacked") return !m.acked_at;
    if (filter === "overdue") return m.ack_overdue;
    return true;
  }) || [];

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · M1 / T4 / C1</div>
      <h1>Message triage</h1>
      <p className="page-lead">
        Red-flag messages (symptoms, medication questions, eating-disorder warning signs) route to the dietitian
        the same day and are never auto-replied. The classifier only routes; it never gives clinical advice.
      </p>

      <InfoCallout title="Automated patient-facing text policy (C1)" tone="warning">
        The only automated patient-facing texts are the fixed consent-gated notification "
        {config.consent.portal_notification}" (no health information) and the fixed emergency notice template "
        {config.consent.emergency_notice}". Red-flag messages receive no automatic reply.
      </InfoCallout>

      {isAdmin && !bgToken && (
        <div className="card">
          <SectionTitle sub="A1: platform admin needs break-glass to read message content.">Break-glass required</SectionTitle>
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
          <InfoCallout title={`LLM adapter: ${data.llm_adapter.label}`} tone="info">
            {data.llm_adapter.note} Synthetic data only: no PHI. {data.scope_note}
          </InfoCallout>

          <div className="card">
            <SectionTitle sub="Deterministic mock classifier · no network calls · no auto-reply.">
              Try the classifier (sandbox)
            </SectionTitle>
            <label className="form-field">
              <span>Synthetic message text</span>
              <textarea rows={2} value={testBody} onChange={(e) => setTestBody(e.target.value)} />
            </label>
            <button className="btn btn-primary" onClick={runClassifier}>Classify &amp; route</button>
            {testError && <ErrorBox error={testError} />}
            {testResult && (
              <div className="gate-result">
                <div className="list-row">
                  <strong>Result: {testResult.status}</strong>
                  <div className="chip-row">
                    <StatusChip status={testResult.red_flag ? "RED_FLAG" : "PASS"}>{testResult.route}</StatusChip>
                    <StatusChip status="NOT_APPLICABLE">auto_reply: none</StatusChip>
                  </div>
                </div>
                <div>{testResult.plain_english}</div>
                <div className="small">message_type: <strong>{testResult.message_type}</strong> · classifier: {testResult.classifier}</div>
                {testResult.fired_rules?.length > 0 && (
                  <ul className="list compact">
                    {testResult.fired_rules.map((r) => (
                      <li key={r.id}>
                        <span className="mono">{r.id}</span> · {r.label} · matched: {r.matched_phrases.join(", ")}
                      </li>
                    ))}
                  </ul>
                )}
                <div className="small muted">Emergency notice template: “{testResult.emergency_notice?.text}”</div>
              </div>
            )}
          </div>

          <div className="card">
            <SectionTitle
              sub={`${data.shown} of ${data.total} messages shown · as of ${data.as_of}`}
              right={
                <div className="chip-row">
                  {["all", "red", "unacked", "overdue"].map((f) => (
                    <button key={f} className={`btn btn-small ${filter === f ? "btn-primary" : ""}`} onClick={() => setFilter(f)}>
                      {f === "red" ? "Red flags" : f === "unacked" ? "Unacknowledged" : f === "overdue" ? "ACK overdue" : "All"}
                    </button>
                  ))}
                </div>
              }
            >
              Message queue
            </SectionTitle>
            {filtered.length === 0 ? <div className="empty">No messages match this filter.</div> : (
              <div className="message-list">
                {filtered.slice(0, 60).map((m) => (
                  <article key={m.id} className={`message-card ${m.triage?.red_flag ? "red-flag" : ""}`}>
                    <div className="message-head">
                      <div>
                        <strong>{m.patient_display_name}</strong>
                        <span className="muted small"> · {m.id} · {prettyDate(m.received_at)} · {m.channel}</span>
                      </div>
                      <div className="chip-row">
                        {m.triage?.red_flag && <StatusChip status="RED_FLAG">RED FLAG</StatusChip>}
                        <StatusChip status={m.ack_status} />
                        <span className="chip chip-neutral">{m.message_type}</span>
                      </div>
                    </div>
                    {m.body ? (
                      <div className="message-body">“{m.body}”</div>
                    ) : (
                      <div className="message-body muted">Clinical message content hidden for this role (A2 minimum necessary).</div>
                    )}
                    <div className="message-meta small muted">
                      ACK due {m.ack_due_on || "—"} · acked {m.acked_at ? prettyDate(m.acked_at) : "not yet"}
                      {m.ack_overdue ? " · OVERDUE" : ""}
                    </div>
                    {m.triage && (
                      <div className="message-triage small">
                        {m.triage.fired_rules?.length > 0 ? (
                          m.triage.fired_rules.map((r) => (
                            <div key={r.id}>
                              <span className="mono">{r.id}</span>: {r.label} — matched “{r.matched_phrases.join("”, “")}”
                            </div>
                          ))
                        ) : (
                          <div>No M1 rule fired · route: {m.triage.route} · auto_reply: none</div>
                        )}
                        <div className="muted">
                          classifier: {m.triage.classifier} · no automatic reply was sent
                        </div>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
