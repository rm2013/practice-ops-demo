import React, { useEffect, useState } from "react";
import { apiGet } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip } from "../components/Ui";

function pct(v) {
  if (v === null || v === undefined) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

function ci(interval) {
  if (!interval) return "—";
  return `[${(interval[0] * 100).toFixed(1)}%, ${(interval[1] * 100).toFixed(1)}%]`;
}

export default function EvalPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let mounted = true;
    apiGet("/api/eval")
      .then((d) => { if (mounted) setData(d); })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, []);

  if (error) return <div className="page"><h1>Evaluation</h1><ErrorBox error={error} /></div>;
  if (!data) return <div className="page"><Loading /></div>;

  const cm = data.confusion_matrix;
  return (
    <div className="page">
      <div className="page-kicker">M1 red-flag golden set · synthetic messages</div>
      <h1>Evaluation &amp; metrics</h1>
      <p className="page-lead">
        Recall is the safety metric: every red-flag message the classifier misses never gets same-day routing.
        Metrics below are reported honestly, including missed cases.
      </p>

      <InfoCallout title="Honest result" tone="danger">
        {data.honest_statement}
      </InfoCallout>

      <div className="stats-grid">
        <div className="stat-card stat-danger">
          <div className="stat-label">Red-flag recall (safety)</div>
          <div className="stat-value">{pct(data.recall)}</div>
          <div className="stat-hint">Wilson 95% CI {ci(data.recall_wilson_95)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Precision</div>
          <div className="stat-value">{pct(data.precision)}</div>
          <div className="stat-hint">Wilson 95% CI {ci(data.precision_wilson_95)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">F2 score (beta=2)</div>
          <div className="stat-value">{data.f2.toFixed(3)}</div>
          <div className="stat-hint">Weights recall 4× precision</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Golden set evaluated</div>
          <div className="stat-value">{data.evaluated}</div>
          <div className="stat-hint">{data.red_flag_cases} red-flag · {data.non_red_flag_cases} non-red-flag</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <SectionTitle sub="Rows = gold label; columns = predicted label.">Confusion matrix</SectionTitle>
          <div className="table-wrap">
            <table className="confusion-table">
              <thead>
                <tr><th>Gold</th><th>Predicted red flag</th><th>Predicted not red flag</th></tr>
              </thead>
              <tbody>
                {cm.table.map((row) => (
                  <tr key={row.gold}>
                    <th>{row.gold}</th>
                    <td className={row.gold === "red_flag" ? "cm-tp" : "cm-fp"}>{row.gold === "red_flag" ? row.pred_red_flag : row.pred_red_flag}</td>
                    <td className={row.gold === "red_flag" ? "cm-fn" : "cm-tn"}>{row.gold === "red_flag" ? row.pred_not_red_flag : row.pred_not_red_flag}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="small muted">
            TP={data.true_positives} · FP={data.false_positives} · FN={data.false_negatives} · TN={data.true_negatives}
          </div>
          <div className="small muted" style={{ marginTop: 8 }}>{data.metrics_note}</div>
        </div>

        <div className="card">
          <SectionTitle sub="How the numbers were computed">Method</SectionTitle>
          <ul className="list compact">
            <li><strong>Classifier:</strong> {data.classifier} (no network calls).</li>
            <li><strong>Recall</strong> = TP / (TP + FN) — safety metric.</li>
            <li><strong>Precision</strong> = TP / (TP + FP).</li>
            <li><strong>F2</strong> = 5·P·R / (4·P + R).</li>
            <li><strong>Intervals:</strong> Wilson score 95% intervals (z = 1.95996).</li>
            <li><strong>Golden messages in demo DB:</strong> {data.golden_messages_in_db} of {data.dataset_message_count} synthetic messages.</li>
            <li><strong>Optional LLM adapter:</strong> {data.llm_adapter.label}; disabled and fails closed without keys. Any AI output would be a draft a dietitian must accept before saving.</li>
          </ul>
        </div>
      </div>

      <div className="card">
        <SectionTitle sub={`${data.missed_cases.length} red-flag golden cases were not flagged. These are safety gaps.`}>
          Missed cases (false negatives)
        </SectionTitle>
        {data.missed_cases.length === 0 ? <div className="empty">No missed cases.</div> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Message</th><th>Gold note</th><th>Why missed</th><th>Outcome</th></tr></thead>
              <tbody>
                {data.missed_cases.map((m) => (
                  <tr key={m.id}>
                    <td className="mono">{m.id}</td>
                    <td>“{m.body}”</td>
                    <td className="small">{m.gold_note}</td>
                    <td className="small">{m.why_missed}</td>
                    <td><StatusChip status="FAIL">MISSED</StatusChip></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <SectionTitle sub={`${data.false_positive_cases.length} non-red-flag golden cases were flagged (over-routing, not a missed emergency).`}>
          False positives
        </SectionTitle>
        {data.false_positive_cases.length === 0 ? <div className="empty">No false positives.</div> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Message</th><th>Gold note</th><th>Fired rules</th></tr></thead>
              <tbody>
                {data.false_positive_cases.map((m) => (
                  <tr key={m.id}>
                    <td className="mono">{m.id}</td>
                    <td>“{m.body}”</td>
                    <td className="small">{m.gold_note}</td>
                    <td className="small">
                      {(m.fired_rules || []).map((r) => `${r.id}: ${(r.matched_phrases || []).join(", ")}`).join(" · ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <SectionTitle sub="Every golden case and its deterministic prediction.">Golden set detail</SectionTitle>
        <div className="table-wrap">
          <table>
            <thead><tr><th>ID</th><th>Message</th><th>Gold</th><th>Predicted</th><th>Outcome</th><th>Note</th></tr></thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.id} className={r.outcome === "FN" ? "row-danger" : ""}>
                  <td className="mono">{r.id}</td>
                  <td className="small">“{r.body}”</td>
                  <td><StatusChip status={r.gold_label ? "RED_FLAG" : "PASS"}>{r.gold_label ? "red flag" : "not"}</StatusChip></td>
                  <td><StatusChip status={r.predicted_label ? "RED_FLAG" : "PASS"}>{r.predicted_label ? "red flag" : "not"}</StatusChip></td>
                  <td><StatusChip status={r.outcome === "FN" ? "FAIL" : r.outcome === "FP" ? "REVIEW" : "PASS"}>{r.outcome}</StatusChip></td>
                  <td className="small">{r.gold_note}{r.hard_case ? " · hard case" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
