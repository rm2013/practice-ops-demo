import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiPost } from "./api";
import HowToRead from "./components/HowToRead";
import DashboardPage from "./pages/DashboardPage";
import PatientsPage from "./pages/PatientsPage";
import LicenceMatrixPage from "./pages/LicenceMatrixPage";
import CompliancePage from "./pages/CompliancePage";
import MessagesPage from "./pages/MessagesPage";
import IntakesPage from "./pages/IntakesPage";
import BreakGlassPage from "./pages/BreakGlassPage";
import AuditPage from "./pages/AuditPage";
import RulePacksPage from "./pages/RulePacksPage";
import OffboardingPage from "./pages/OffboardingPage";
import EvalPage from "./pages/EvalPage";

const PAGE_DEFS = [
  { id: "home", label: "Dashboard", icon: "◈" },
  { id: "patients", label: "Patient directory", icon: "◉" },
  { id: "licence", label: "Licence & payer matrix", icon: "▦" },
  { id: "compliance", label: "Compliance & BAAs", icon: "✓" },
  { id: "messages", label: "Message triage", icon: "✉" },
  { id: "intakes", label: "Intake review", icon: "▤" },
  { id: "breakglass", label: "Break-glass", icon: "⚿" },
  { id: "audit", label: "Audit log", icon: "⛓" },
  { id: "rulepacks", label: "Rule packs", icon: "⚖" },
  { id: "offboarding", label: "Offboarding", icon: "⇥" },
  { id: "eval", label: "Evaluation", icon: "▣" },
];

const ROLE_LABELS = {
  platform_admin: "Platform admin (ManagementCo)",
  practice_owner: "Practice owner (dietitian)",
  dietitian: "Dietitian",
  practice_manager: "Practice manager",
  billing_staff: "Billing staff",
};

function formatRemaining(seconds) {
  if (seconds <= 0) return "expired";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}m ${String(s).padStart(2, "0")}s`;
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [metaError, setMetaError] = useState(null);
  const [userId, setUserId] = useState("diet_priya");
  const [tenantId, setTenantId] = useState("tenant_northstar");
  const [asOf, setAsOf] = useState(null);
  const [page, setPage] = useState("home");
  const [howOpen, setHowOpen] = useState(true);
  const [breakGlass, setBreakGlass] = useState(null);
  const [ownerNotifications, setOwnerNotifications] = useState({});
  const [sandboxRequests, setSandboxRequests] = useState([]);
  const [sandboxEvents, setSandboxEvents] = useState({});
  const [clock, setClock] = useState(Date.now());
  const headsRef = useRef({});
  const queueRef = useRef(Promise.resolve());
  const [toast, setToast] = useState(null);

  useEffect(() => {
    let mounted = true;
    apiGet("/api/meta")
      .then((m) => {
        if (!mounted) return;
        setMeta(m);
        setAsOf(m.config.demo.date);
        for (const t of m.tenants) {
          headsRef.current[t.id] = t.audit_head || { seq: 0, entry_hash: "0".repeat(64) };
        }
      })
      .catch((e) => setMetaError(e));
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    const timer = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(t);
  }, [toast]);

  const identity = useMemo(() => {
    if (!meta) return null;
    return meta.users.find((u) => u.id === userId) || null;
  }, [meta, userId]);

  const tenant = useMemo(() => {
    if (!meta) return null;
    return meta.tenants.find((t) => t.id === tenantId) || null;
  }, [meta, tenantId]);

  const remainingSeconds = useMemo(() => {
    if (!breakGlass) return 0;
    return Math.max(0, Math.floor((new Date(breakGlass.expiresAt).getTime() - clock) / 1000));
  }, [breakGlass, clock]);

  const activeBgToken =
    breakGlass && breakGlass.tenantId === tenantId && remainingSeconds > 0 ? breakGlass.token : null;

  const appendSandbox = useCallback((tid, event) => {
    const run = async () => {
      const head = headsRef.current[tid] || { seq: 0, entry_hash: "0".repeat(64) };
      const entry = await apiPost("/api/sandbox/audit/append", {
        tenant_id: tid,
        seq: head.seq + 1,
        prev_hash: head.entry_hash,
        ...event,
      });
      headsRef.current[tid] = { seq: entry.seq, entry_hash: entry.entry_hash };
      setSandboxEvents((prev) => ({
        ...prev,
        [tid]: [...(prev[tid] || []), entry],
      }));
      return entry;
    };
    const p = queueRef.current.then(run, run);
    queueRef.current = p.catch(() => {});
    return p;
  }, []);

  const logRecordView = useCallback(async (resource, count, extra = {}) => {
    if (!identity || !tenantId) return;
    try {
      await appendSandbox(tenantId, {
        actor_id: identity.id,
        actor_role: identity.role,
        action: "record.viewed",
        entity_type: resource,
        entity_id: null,
        detail: {
          resource,
          count,
          role: identity.role,
          break_glass: identity.role === "platform_admin",
          as_of: asOf,
          ...extra,
        },
      });
    } catch (e) {
      // Sandbox logging must not break the page.
    }
  }, [appendSandbox, identity, tenantId, asOf]);

  const handleUserChange = (newUserId) => {
    if (!meta) return;
    const u = meta.users.find((x) => x.id === newUserId);
    setUserId(newUserId);
    if (u?.tenant_id) setTenantId(u.tenant_id);
    setPage("home");
  };

  const handleBreakGlassRequested = useCallback(async (grant, reason, minutes) => {
    const now = new Date();
    const normalized = {
      ...grant,
      reason,
      tenantId: grant.tenant_id || tenantId,
      adminId: grant.admin_id || userId,
      adminName: identity?.name || "Platform admin",
      requestedAt: now.toISOString().replace(/\.\d{3}Z$/, "Z"),
      remainingSeconds: grant.remaining_seconds,
    };
    setBreakGlass(normalized);
    const req = {
      id: `sandbox_${now.getTime()}`,
      tenant_id: normalized.tenantId,
      admin_id: normalized.adminId,
      admin_name: normalized.adminName,
      reason,
      created_at: normalized.requestedAt,
      expires_at: grant.expires_at,
      duration_minutes: grant.grant?.duration_minutes || minutes,
      status: "active",
      revoked_at: null,
      revoked_by: null,
      sandbox: true,
    };
    setSandboxRequests((prev) => [req, ...prev]);
    const notification = {
      title: "Platform admin break-glass access is active",
      message: `Platform admin ${normalized.adminName} requested break-glass access for: ${reason}`,
      expiresAt: grant.expires_at,
      reason,
      adminName: normalized.adminName,
      requestId: req.id,
    };
    setOwnerNotifications((prev) => ({ ...prev, [normalized.tenantId]: notification }));
    await appendSandbox(normalized.tenantId, {
      actor_id: normalized.adminId,
      actor_role: "platform_admin",
      action: "break_glass.requested",
      entity_type: "tenant",
      entity_id: normalized.tenantId,
      detail: { reason, duration_minutes: req.duration_minutes, expires_at: grant.expires_at },
    });
    await appendSandbox(normalized.tenantId, {
      actor_id: "system",
      actor_role: "system",
      action: "break_glass.owner_notified",
      entity_type: "tenant",
      entity_id: normalized.tenantId,
      detail: { owner_notified: true, reason, expires_at: grant.expires_at },
    });
    setToast(`Break-glass active until ${grant.expires_at} — owner notified.`);
  }, [appendSandbox, identity, tenantId, userId]);

  const handleRevokeBreakGlass = useCallback(async (tid) => {
    if (!identity) return;
    await appendSandbox(tid, {
      actor_id: identity.id,
      actor_role: identity.role,
      action: "break_glass.revoked",
      entity_type: "tenant",
      entity_id: tid,
      detail: { revoked_by: identity.id, role: identity.role },
    });
    setOwnerNotifications((prev) => {
      const cur = prev[tid];
      if (!cur) return prev;
      return { ...prev, [tid]: { ...cur, revoked: true, revokedAt: new Date().toISOString() } };
    });
    setSandboxRequests((prev) => prev.map((r) => r.tenant_id === tid && r.status === "active"
      ? { ...r, status: "revoked", revoked_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"), revoked_by: identity.id }
      : r));
    setBreakGlass((prev) => (prev && prev.tenantId === tid ? null : prev));
    setToast("Break-glass access revoked by the practice owner.");
  }, [appendSandbox, identity]);

  const handleBreakGlassRequest = useCallback(async (reason, minutes) => {
    const grant = await apiPost("/api/sandbox/break-glass", {
      tenant_id: tenantId,
      reason,
      minutes,
    }, { identity });
    await handleBreakGlassRequested(grant, reason, minutes);
    return grant;
  }, [handleBreakGlassRequested, identity, tenantId]);

  if (metaError) {
    return <div className="fatal">Could not load demo metadata: {metaError.message}</div>;
  }
  if (!meta || !identity || !tenant) {
    return <div className="loading-screen">Loading practice-ops-demo…</div>;
  }

  const config = meta.config;
  const notification = ownerNotifications[tenantId];
  const isOwnerOfTenant =
    identity.role === "practice_owner" && identity.tenant_id === tenantId;
  const adminTenant = identity.role === "platform_admin";

  const ctx = {
    meta,
    config,
    identity,
    tenant,
    tenantId,
    asOf,
    bgToken: activeBgToken,
    breakGlass,
    remainingSeconds,
    ownerNotification: notification,
    isOwnerOfTenant,
    sandboxRequests,
    sandboxEvents,
    appendSandbox,
    logRecordView,
    handleBreakGlassRequest,
    handleRevokeBreakGlass,
    setToast,
    setPage,
    onBreakGlassRequested: handleBreakGlassRequested,
  };

  const renderPage = () => {
    switch (page) {
      case "home": return <DashboardPage ctx={ctx} />;
      case "patients": return <PatientsPage ctx={ctx} />;
      case "licence": return <LicenceMatrixPage ctx={ctx} />;
      case "compliance": return <CompliancePage ctx={ctx} />;
      case "messages": return <MessagesPage ctx={ctx} />;
      case "intakes": return <IntakesPage ctx={ctx} />;
      case "breakglass": return <BreakGlassPage ctx={ctx} />;
      case "audit": return <AuditPage ctx={ctx} />;
      case "rulepacks": return <RulePacksPage ctx={ctx} />;
      case "offboarding": return <OffboardingPage ctx={ctx} />;
      case "eval": return <EvalPage ctx={ctx} />;
      default: return <DashboardPage ctx={ctx} />;
    }
  };

  const tenantUsers = meta.users.filter((u) => u.tenant_id === tenantId);

  return (
    <div className="app-shell">
      <div className="top-banner" role="alert">
        {config.demo.banner}
      </div>

      <header className="app-header">
        <div className="brand-block">
          <div className="brand-mark">MD</div>
          <div>
            <div className="brand-title">practice-ops-demo</div>
            <div className="brand-subtitle">ManagementCo operations console · synthetic demo</div>
          </div>
        </div>

        <div className="identity-controls">
          <label>
            <span>Demo identity</span>
            <select value={userId} onChange={(e) => handleUserChange(e.target.value)}>
              {meta.users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} — {ROLE_LABELS[u.role] || u.role}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Tenant</span>
            <select
              value={tenantId}
              disabled={!adminTenant}
              onChange={(e) => setTenantId(e.target.value)}
              title={!adminTenant ? "Practice staff are restricted to their own tenant." : "Choose a synthetic tenant"}
            >
              {meta.tenants.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.state})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{config.demo.date_label}</span>
            <input
              type="date"
              value={asOf || ""}
              onChange={(e) => setAsOf(e.target.value)}
              title="Sandbox-only date picker: recalculates timers without changing stored data"
            />
          </label>
        </div>

        <div className="header-tags">
          <span className="tag tag-synthetic">{config.demo.synthetic_banner}</span>
          <span className="tag tag-sandbox">{config.demo.sandbox_label}</span>
          <span className="tag tag-readonly">Read-only API · no server writes</span>
        </div>
      </header>

      <div className="dataset-strip">
        <span className="dataset-label">{meta.dataset.label}</span>
        <span className="dataset-sep">·</span>
        <span>Showing as of <strong>{asOf}</strong></span>
        <span className="dataset-sep">·</span>
        <span>Role: <strong>{ROLE_LABELS[identity.role] || identity.role}</strong></span>
        <span className="dataset-sep">·</span>
        <span>{meta.llm_adapter.label}</span>
      </div>

      {breakGlass && breakGlass.tenantId === tenantId && (adminTenant || isOwnerOfTenant) && (
        <div className={`breakglass-banner ${remainingSeconds <= 0 ? "expired" : ""}`}>
          <strong>Break-glass active (sandbox)</strong> · {breakGlass.adminName} · reason: “{breakGlass.reason}” ·{" "}
          {remainingSeconds > 0 ? (
            <span>remaining <strong className="mono">{formatRemaining(remainingSeconds)}</strong> · expires {breakGlass.expiresAt}</span>
          ) : (
            <span>expired at {breakGlass.expiresAt}</span>
          )}
          {isOwnerOfTenant && remainingSeconds > 0 && (
            <button className="btn btn-danger btn-small" onClick={() => handleRevokeBreakGlass(tenantId)}>
              Revoke break-glass
            </button>
          )}
          {adminTenant && (
            <button className="btn btn-small" onClick={() => setBreakGlass(null)}>
              End sandbox session
            </button>
          )}
        </div>
      )}

      {isOwnerOfTenant && notification && (
        <div className={`owner-notification ${notification.revoked ? "revoked" : ""}`}>
          <div>
            <strong>Owner notification:</strong> {notification.title} — {notification.message}
            {notification.revoked ? (
              <span> · Revoked at {notification.revokedAt}</span>
            ) : (
              <span> · Expires {notification.expiresAt} ({formatRemaining(Math.max(0, Math.floor((new Date(notification.expiresAt).getTime() - clock) / 1000)))})</span>
            )}
          </div>
          {!notification.revoked && (
            <button className="btn btn-danger btn-small" onClick={() => handleRevokeBreakGlass(tenantId)}>
              Revoke now
            </button>
          )}
        </div>
      )}

      <HowToRead open={howOpen} onToggle={() => setHowOpen((v) => !v)} config={config} />

      <div className="workspace">
        <nav className="sidebar" aria-label="Demo pages">
          <div className="sidebar-section-label">Console</div>
          {PAGE_DEFS.map((p) => (
            <button
              key={p.id}
              className={`nav-item ${page === p.id ? "active" : ""}`}
              onClick={() => setPage(p.id)}
            >
              <span className="nav-icon">{p.icon}</span>
              <span>{p.label}</span>
              {p.id === "messages" && isOwnerOfTenant && (
                <span className="nav-dot" title="Open messages" />
              )}
            </button>
          ))}
          <div className="sidebar-footer">
            <div className="sidebar-note">
              ManagementCo provides software, scheduling, billing support and admin services.
              Each practice tenant is owned and clinically controlled by its licensed dietitian.
            </div>
            <div className="sidebar-note small">
              Tenants: {meta.tenants.length} · Dietitians: {
                meta.users.filter((u) => ["practice_owner", "dietitian"].includes(u.role)).length
              } · Patients: {meta.dataset.counts.patients} · Messages: {meta.dataset.counts.messages} · Intakes: {meta.dataset.counts.intake_forms}
            </div>
          </div>
        </nav>

        <main className="main-content">
          {renderPage()}
        </main>
      </div>

      <footer className="app-footer">
        <div>
          <strong>Demo, not legal or compliance advice.</strong> Synthetic demo — not medical advice —
          not a HIPAA-compliant product — no real patient data.
        </div>
        <div className="footer-small">
          {config.demo.unapproved_label} · All thresholds are sample values in config/demo.yaml
        </div>
      </footer>

      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
