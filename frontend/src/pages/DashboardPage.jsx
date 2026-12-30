import React, { useEffect, useState } from "react";
import { apiGet } from "../api";
import { ErrorBox, InfoCallout, Loading, SectionTitle, StatCard, StatusChip, prettyDate } from "../components/Ui";
import { BreakGlassRequestForm } from "./BreakGlassPage";

const ROLE_TITLES = {
  practice_owner: "Manager home",
  dietitian: "Clinical home",
  practice_manager: "Manager home",
  billing_staff: "Billing home",
  platform_admin: "Platform admin home",
};

export default function DashboardPage({ ctx }) {
  const { meta, config, identity, tenant, tenantId, asOf, bgToken, breakGlass, logRecordView, setPage } = ctx;
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [adminComp, setAdminComp] = useState(null);

  const isAdmin = identity.role === "platform_admin";
  const canFetchPatientData = !isAdmin || Boolean(bgToken);

  useEffect(() => {
    let mounted = true;
    setError(null);
    if (isAdmin) {
      apiGet(`/api/compliance/${tenantId}`, { identity })
        .then((c) => { if (mounted) setAdminComp(c); })
        .catch((e) => { if (mounted) setAdminComp({ error: e.message }); });
    }
    if (!canFetchPatientData) {
      setData(null);
      return () => { mounted = false; };
    }
    apiGet(`/api/dashboard/${tenantId}`, { identity, asOf, bgToken })
      .then((d) => {
        if (!mounted) return;
        setData(d);
        logRecordView("dashboard", d.summary?.patients || 0, { scope: d.data_scope });
      })
      .catch((e) => { if (mounted) setError(e); });
    return () => { mounted = false; };
  }, [identity, tenantId, asOf, bgToken, isAdmin, canFetchPatientData, logRecordView]);

  if (isAdmin && !bgToken) {
    return (
      <div className="page">
        <div className="page-kicker">ManagementCo · platform admin</div>
        <h1>{ROLE_TITLES.platform_admin}</h1>
        <p className="page-lead">
          ManagementCo provides software, scheduling, billing support and administrative services.
          Platform admin has <strong>no access to patient data by default</strong> (A1).
        </p>
        <div className="stats-grid">
          <StatCard label="Practice tenants" value={meta.tenants.length} hint="Each owned and clinically controlled by a licensed dietitian" />
          <StatCard label="Dietitians" value={meta.dataset.counts.dietitians} hint="Licensed in different states" />
          <StatCard label="Patients" value={meta.dataset.counts.patients} hint="Synthetic records" />
          <StatCard label="Messages" value={meta.dataset.counts.messages} hint="Synthetic records" />
          <StatCard label="Intake forms" value={meta.dataset.counts.intake_forms} hint="Synthetic records" />
        </div>
        <InfoCallout title="A1 · Platform admin access" tone="warning">
          Patient data is blocked without a break-glass request. Break-glass requires a reason, is time-limited,
          is logged in the tenant's audit chain, and is visible to the practice owner.
        </InfoCallout>
        <div className="card">
          <SectionTitle sub={`Selected tenant: ${tenant.name}`}>Request break-glass to view patient data</SectionTitle>
          <BreakGlassRequestForm ctx={ctx} />
          <div className="button-row">
            <button className="btn btn-primary" onClick={() => setPage("patients")}>
              Open patient directory
            </button>
            <button className="btn" onClick={() => setPage("compliance")}>View compliance & BAAs</button>
          </div>
        </div>
        {adminComp && !adminComp.error && (
          <div className="grid-2">
            <div className="card">
              <SectionTitle sub="Governance metadata (no patient data)">Tenant BAA with ManagementCo</SectionTitle>
              <div className="kv-row">
                <span>Status</span>
                <StatusChip status={adminComp.tenant_baa.status} />
              </div>
              <div className="kv-row"><span>Signed on</span><span>{adminComp.tenant_baa.signed_on || "—"}</span></div>
              <div className="kv-row">
                <span>Vendor BAAs blocked</span>
                <span>{adminComp.vendors.filter((v) => !v.feature_enabled).length} of {adminComp.vendors.length}</span>
              </div>
              <div className="kv-row">
                <span>Rule packs</span>
                <span>{adminComp.rule_packs.length} ({adminComp.rule_packs.filter((p) => p.status === "active").length} active)</span>
              </div>
              <div className="kv-row">
                <span>Data-use live check</span>
                <StatusChip status={adminComp.data_use.live_attempt.status} />
              </div>
            </div>
            <div className="card">
              <SectionTitle sub="Tenants in this synthetic demo">Tenant switcher</SectionTitle>
              <div className="tenant-list">
                {meta.tenants.map((t) => (
                  <div key={t.id} className={`tenant-list-row ${t.id === tenantId ? "selected" : ""}`}>
                    <div>
                      <strong>{t.name}</strong>
                      <div className="muted small">State: {t.state} · BAA: {t.baa_status} · Chain seq {t.audit_head?.seq}</div>
                    </div>
                    <StatusChip status={t.audit_chain_valid ? "VALID" : "FAIL"}>
                      {t.audit_chain_valid ? "audit chain valid" : "audit chain broken"}
                    </StatusChip>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  if (error) {
    return (
      <div className="page">
        <h1>{ROLE_TITLES[identity.role]}</h1>
        <ErrorBox error={error} />
        {isAdmin && (
          <div className="card">
            <BreakGlassRequestForm ctx={ctx} />
          </div>
        )}
      </div>
    );
  }
  if (!data) return <div className="page"><Loading /></div>;

  const role = identity.role;
  const showClinical = ["practice_owner", "dietitian", "platform_admin"].includes(role);
  const showMessages = role !== "billing_staff";
  const showBilling = role !== "practice_manager" && role !== "dietitian";
  const s = data.summary;

  return (
    <div className="page">
      <div className="page-kicker">{tenant.name} · {tenant.state}</div>
      <h1>{ROLE_TITLES[role]}</h1>
      <p className="page-lead">
        {isAdmin
          ? "Break-glass patient-data view. Every record access is added to the tenant's audit chain."
          : role === "practice_manager"
            ? "Operational view with minimum-necessary fields (A2): no clinical note bodies, message bodies or intake answers."
            : role === "billing_staff"
              ? "Billing view with minimum-necessary fields (A2): payer enrollment, GFE timing and billing deadlines only."
              : "Today's visits, incomplete intakes, unsigned notes, messages and deadlines for this synthetic practice."}
      </p>

      <div className="stats-grid">
        <StatCard label="Today's visits" value={s.today_visits} hint={`On ${asOf}`} />
        {s.incomplete_intakes !== undefined && (
          <StatCard label="Incomplete intakes" value={s.incomplete_intakes} hint="Evidence-first review" tone={s.incomplete_intakes ? "warn" : "default"} />
        )}
        {role !== "billing_staff" && (
          <StatCard label="Unsigned notes > 24h" value={s.unsigned_notes_overdue} hint="T4 sample limit" tone={s.unsigned_notes_overdue ? "danger" : "default"} />
        )}
        {s.messages_unacked !== undefined && (
          <StatCard label="Messages unacknowledged" value={s.messages_unacked} hint={`${s.messages_total} total`} />
        )}
        {s.red_flags_unacked !== undefined && (
          <StatCard label="Red-flag messages unacked" value={s.red_flags_unacked} hint={`${s.red_flags_total} red-flag total`} tone={s.red_flags_unacked ? "danger" : "default"} />
        )}
        {role !== "billing_staff" && (
          <StatCard label="Record-access open" value={s.open_record_access} hint="T3: 15 calendar days" />
        )}
        {s.medicare_alerts !== undefined && role !== "billing_staff" && (
          <StatCard label="Medicare MNT alerts" value={s.medicare_alerts} hint="T2 warnings / blocks" tone={s.medicare_alerts ? "warn" : "default"} />
        )}
      </div>

      {data.data_scope !== "clinical" && (
        <InfoCallout title={`Minimum necessary (A2) · ${data.data_scope}`} tone="info">
          The API and UI remove clinical content for this role. Patient fields returned: {data.patients?.length ? Object.keys(data.patients[0]).join(", ") : "none"}.
        </InfoCallout>
      )}

      <div className="card">
        <SectionTitle sub={`Scheduled on ${asOf} · times shown in UTC`}>Today's visits</SectionTitle>
        {data.today_visits.length === 0 ? <div className="empty">No visits scheduled on this date.</div> : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th><th>Patient</th><th>Modality</th><th>Dietitian</th>
                  {showBilling && <th>Payer</th>}
                  {role !== "billing_staff" && <th>L1 licence</th>}
                  <th>L2 payer</th><th>T1 GFE</th>
                </tr>
              </thead>
              <tbody>
                {data.today_visits.map((a) => (
                  <tr key={a.id}>
                    <td className="mono small">{prettyDate(a.scheduled_at)}</td>
                    <td>{a.patient_display_name}</td>
                    <td>{a.modality}</td>
                    <td>{a.dietitian_name}</td>
                    {showBilling && <td>{a.payer_name || (a.is_self_pay ? "Self-pay" : "—")}</td>}
                    {role !== "billing_staff" && (
                      <td>
                        {a.licence_result && <StatusChip status={a.licence_result.status} />}
                        {role !== "billing_staff" && a.licence_result?.message && (
                          <div className="small muted">{a.licence_result.message}</div>
                        )}
                      </td>
                    )}
                    <td>
                      <StatusChip status={a.payer_result?.status} />
                      <div className="small muted">{a.payer_result?.message}</div>
                    </td>
                    <td>
                      <StatusChip status={a.gfe_result?.status} />
                      <div className="small muted">{a.gfe_result?.required ? `due ${a.gfe_result?.due_on}` : a.gfe_result?.message}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <SectionTitle sub="Source quotes and review reasons are shown only to clinical roles.">Incomplete intakes</SectionTitle>
          {data.incomplete_intakes.length === 0 ? <div className="empty">No intakes need review.</div> : (
            <ul className="list">
              {data.incomplete_intakes.map((i) => (
                <li key={i.id}>
                  <div className="list-row">
                    <strong>{i.patient_display_name}</strong>
                    <StatusChip status={i.status} />
                  </div>
                  <div className="small muted">Submitted {i.submitted_on}</div>
                  {i.reasons?.length > 0 && (
                    <div className="small">{i.reasons.join(" · ")}</div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        {role !== "billing_staff" && (
          <div className="card">
            <SectionTitle sub="T4: unsigned more than 24 hours after the visit.">Unsigned notes</SectionTitle>
            {data.unsigned_notes.length === 0 ? <div className="empty">No unsigned notes past 24 hours.</div> : (
              <ul className="list">
                {data.unsigned_notes.map((a) => (
                  <li key={a.id}>
                    <div className="list-row">
                      <strong>{a.patient_display_name}</strong>
                      <StatusChip status="OVERDUE" />
                    </div>
                    <div className="small muted">
                      Visit {prettyDate(a.scheduled_at)} · {a.note_result?.message}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {showMessages && (
          <div className="card">
            <SectionTitle sub="Red flags route to the dietitian the same day; never auto-replied.">Message snapshot</SectionTitle>
            {data.messages.length === 0 ? <div className="empty">No messages available for this role.</div> : (
              <ul className="list">
                {data.messages.slice(0, 6).map((m) => (
                  <li key={m.id}>
                    <div className="list-row">
                      <strong>{m.patient_display_name}</strong>
                      <div className="chip-row">
                        {m.red_flag && <StatusChip status="RED_FLAG" />}
                        <StatusChip status={m.ack_status} />
                      </div>
                    </div>
                    {m.body ? (
                      <div className="small">{m.body}</div>
                    ) : (
                      <div className="small muted">Clinical message content hidden (A2 minimum necessary).</div>
                    )}
                    <div className="small muted">
                      {prettyDate(m.received_at)} · {m.message_type} · ACK due {m.ack_due_on}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="card">
          <SectionTitle sub="Combined timer and review queue for the selected demo date.">Deadlines &amp; alerts</SectionTitle>
          {data.deadlines.length === 0 ? <div className="empty">No deadlines or alerts.</div> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Due</th><th>Type</th><th>Item</th><th>Status</th><th>Detail</th></tr></thead>
                <tbody>
                  {data.deadlines.slice(0, 14).map((d, idx) => (
                    <tr key={idx}>
                      <td className="mono small">{d.due_on || "—"}</td>
                      <td>{d.type}</td>
                      <td>{d.title}</td>
                      <td><StatusChip status={d.status} /></td>
                      <td className="small">{d.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
