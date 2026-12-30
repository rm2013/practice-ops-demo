import React from "react";

export function StatusChip({ status, children }) {
  const s = String(status ?? "NA").toUpperCase();
  let cls = "chip chip-neutral";
  if (["PASS", "SUPPORTED", "SIGNED", "ACTIVE", "VALID", "OK"].includes(s)) cls = "chip chip-pass";
  else if (["REVIEW", "WARNING", "PENDING", "EXPIRING_SOON", "FLAGGED", "SIGNED_BEFORE_UPDATED_TERMS"].includes(s)) cls = "chip chip-review";
  else if (["FAIL", "BLOCKED", "OVERDUE", "DENIED", "UNSIGNED", "RED_FLAG", "CRITICAL"].includes(s)) cls = "chip chip-fail";
  else if (["NOT_APPLICABLE", "NOT_REQUIRED", "N/A"].includes(s)) cls = "chip chip-na";
  else if (["ROUTE_TO_MANAGER", "ROUTED"].includes(s)) cls = "chip chip-route";
  else if (["DUE"].includes(s)) cls = "chip chip-review";
  return <span className={cls}>{children ?? s}</span>;
}

export function Banner({ children, kind = "warning" }) {
  return <div className={`banner banner-${kind}`}>{children}</div>;
}

export function InfoCallout({ title, children, tone = "info" }) {
  return (
    <div className={`callout callout-${tone}`}>
      {title && <div className="callout-title">{title}</div>}
      <div className="callout-body">{children}</div>
    </div>
  );
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="error-box">
      <div className="error-title">Access or request blocked</div>
      <div>{error.message || String(error)}</div>
      {error.data?.reason && <div className="mono small">reason: {error.data.reason}</div>}
      {onRetry && (
        <button className="btn btn-small" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Loading({ label = "Loading synthetic data…" }) {
  return <div className="loading">{label}</div>;
}

export function JsonBlock({ value, maxHeight }) {
  return (
    <pre className="json-block" style={maxHeight ? { maxHeight, overflow: "auto" } : undefined}>
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function SectionTitle({ children, sub, right }) {
  return (
    <div className="section-title-row">
      <div>
        <h2>{children}</h2>
        {sub && <div className="section-sub">{sub}</div>}
      </div>
      {right}
    </div>
  );
}

export function StatCard({ label, value, hint, tone = "default" }) {
  return (
    <div className={`stat-card stat-${tone}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function shortHash(h) {
  if (!h) return "—";
  return `${String(h).slice(0, 10)}…`;
}

export function prettyDate(value) {
  if (!value) return "—";
  const s = String(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  return s.replace("T", " ").replace("Z", " UTC");
}
