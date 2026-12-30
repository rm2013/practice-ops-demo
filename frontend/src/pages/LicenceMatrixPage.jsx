import React, { useEffect, useState } from "react";
import { apiGet } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatusChip, prettyDate } from "../components/Ui";

export default function LicenceMatrixPage({ ctx }) {
  const { identity, tenant, tenantId, asOf, bgToken, logRecordView, config } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError(null);
    apiGet(`/api/licence-matrix/${tenantId}`, { identity, asOf, bgToken })
      .then((d) => {
        if (mounted) {
          setData(d);
          logRecordView("licence_matrix", d.appointments?.length || 0, {});
        }
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, asOf, bgToken, logRecordView]);

  if (error) return <div className="page"><h1>Licence &amp; payer matrix</h1><ErrorBox error={error} /></div>;
  if (!data) return <div className="page"><Loading /></div>;

  const role = identity.role;
  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · L1 / L2 / T1</div>
      <h1>Licence &amp; payer matrix</h1>
      <p className="page-lead">
        Video visits require the dietitian's licence in the patient's state (L1). Insured visits require the
        dietitian's enrollment with that payer (L2). Self-pay and uninsured visits flow to the GFE timer (T1).
      </p>

      <InfoCallout title={config.demo.unapproved_label} tone="info">
        Licence staleness ({data.dietitians[0]?.state_evaluations?.length ? config.licence.staleness_days : config.licence.staleness_days} days),
        GFE timing and payer rules are sample values in config/demo.yaml. States checked: {data.states_checked.join(", ")}.
        Demo date: {data.as_of}.
      </InfoCallout>

      {role === "billing_staff" && (
        <InfoCallout title="Minimum necessary (A2)" tone="info">
          {data.restricted_note || "Licence details are restricted for billing staff."}
        </InfoCallout>
      )}

      {data.dietitians.length > 0 && (
        <div className="card">
          <SectionTitle sub="Licence state, verified date, expiry and L1 result for each patient state.">
            Dietitian licence matrix (L1)
          </SectionTitle>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Dietitian</th><th>Role</th><th>Licence state</th><th>Verified</th><th>Expires</th><th>L1 per patient state</th></tr>
              </thead>
              <tbody>
                {data.dietitians.map((d) => (
                  <tr key={d.id}>
                    <td><strong>{d.name}</strong><div className="small muted mono">{d.id}</div></td>
                    <td>{d.role}{d.is_owner ? " · owner" : ""}</td>
                    <td>{d.licence.state}</td>
                    <td className="mono small">{d.licence.verified_on || "missing"}</td>
                    <td className="mono small">{d.licence.expires_on || "missing"}</td>
                    <td>
                      <div className="eval-list">
                        {d.state_evaluations.map((ev) => (
                          <div key={ev.patient_state} className="eval-row">
                            <span className="mono small">{ev.patient_state}</span>
                            <StatusChip status={ev.result.status} />
                            <span className="small muted">{ev.result.message}</span>
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <SectionTitle sub="Each cell is computed for the selected demo date; missing/inactive/expired enrollment FAILs.">
          Payer enrollment grid (L2)
        </SectionTitle>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Dietitian</th><th>Payer</th><th>Status</th><th>Effective</th><th>End</th><th>L2 result</th></tr>
            </thead>
            <tbody>
              {data.enrollments.map((e) => (
                <tr key={e.id}>
                  <td>{data.dietitians.find((d) => d.id === e.dietitian_id)?.name || e.dietitian_id}</td>
                  <td>{e.payer_name}</td>
                  <td>{e.status}</td>
                  <td className="mono small">{e.effective_on || "—"}</td>
                  <td className="mono small">{e.end_on || "—"}</td>
                  <td><StatusChip status={e.result.status} /><div className="small muted">{e.result.message}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <table>
            <thead>
              <tr><th>Dietitian</th><th>Payer</th><th>Enrollment result as of {data.as_of}</th></tr>
            </thead>
            <tbody>
              {data.payer_grid.map((g) => (
                <tr key={`${g.dietitian_id}-${g.payer_id}`}>
                  <td>{g.dietitian_name}</td>
                  <td>{g.payer_name}</td>
                  <td>
                    <StatusChip status={g.result.status} />
                    <span className="small muted"> {g.result.message}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <SectionTitle sub="Per-visit deterministic L1, L2 and T1 results for the selected demo date.">
          Visit-level checks
        </SectionTitle>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Visit</th><th>Patient</th>
                {role !== "billing_staff" && <th>Patient state</th>}
                <th>Modality</th>
                {role !== "billing_staff" && <th>Dietitian</th>}
                <th>Insurance</th>
                {role !== "billing_staff" && <th>L1 licence</th>}
                <th>L2 payer</th><th>T1 GFE</th>
              </tr>
            </thead>
            <tbody>
              {data.appointments.map((a) => (
                <tr key={a.id}>
                  <td className="mono small">{prettyDate(a.scheduled_at)}<div className="small muted">booked {a.booking_date}</div></td>
                  <td>{a.patient_display_name}</td>
                  {role !== "billing_staff" && <td>{a.patient_state}</td>}
                  <td>{a.modality}</td>
                  {role !== "billing_staff" && <td>{a.dietitian_name}</td>}
                  <td>{a.insurance_type}{a.payer_name ? ` · ${a.payer_name}` : ""}</td>
                  {role !== "billing_staff" && (
                    <td>
                      <StatusChip status={a.licence_result?.status} />
                      <div className="small muted">{a.licence_result?.message}</div>
                    </td>
                  )}
                  <td>
                    <StatusChip status={a.payer_result?.status} />
                    <div className="small muted">{a.payer_result?.message}</div>
                  </td>
                  <td>
                    <StatusChip status={a.gfe_result?.status} />
                    <div className="small muted">{a.gfe_result?.message}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
