import React from "react";

export default function HowToRead({ open, onToggle, config }) {
  return (
    <section className={`how-to-read ${open ? "open" : ""}`}>
      <button className="how-to-read-toggle" onClick={onToggle} aria-expanded={open}>
        <span>
          <strong>How to read this demo</strong>
          <span className="muted"> · synthetic data only · not medical or legal advice</span>
        </span>
        <span>{open ? "Hide ▲" : "Show ▼"}</span>
      </button>
      {open && (
        <div className="how-to-read-body">
          <div className="how-to-grid">
            <div>
              <h4>1. Pick who is looking</h4>
              <p>
                Use the <strong>Demo identity</strong> selector in the top bar. Roles are: platform admin
                (ManagementCo), practice owner (dietitian), dietitian, practice manager and billing staff.
                Practice staff can only see their own tenant; platform admin has no patient-data access by default.
              </p>
            </div>
            <div>
              <h4>2. Pick a tenant and a date</h4>
              <p>
                The tenant switcher lists the three synthetic dietitian-owned practices. The date control is
                labeled <strong>Demo date (fixed)</strong> and defaults to{" "}
                <span className="mono">{config?.demo?.date}</span>. Changing it in this sandbox recalculates
                every timer (GFE, MNT, record access, unsigned notes, message SLAs) on the next API call.
              </p>
            </div>
            <div>
              <h4>3. Read the status chips</h4>
              <p>
                <span className="chip chip-pass">PASS</span> means the deterministic rule is satisfied.{" "}
                <span className="chip chip-review">REVIEW</span> means a dietitian must look (never treated as PASS).{" "}
                <span className="chip chip-fail">FAIL / BLOCKED</span> means a deadline was missed or a gate refused
                the action. <span className="chip chip-route">ROUTE_TO_MANAGER</span> means an out-of-state video visit
                needs manager routing.
              </p>
            </div>
            <div>
              <h4>4. Persisted log vs sandbox session</h4>
              <p>
                The seeded SQLite audit log is <strong>persisted</strong>. Anything you do in this public demo
                happens in your browser session and is labeled <strong>Sandbox session: resets on reload</strong>.
                Both are hash-chained together and the audit page verifies the chain across both.
              </p>
            </div>
            <div>
              <h4>5. Break-glass</h4>
              <p>
                As <strong>platform admin</strong>, open Patient directory. Access is denied until you make a
                break-glass request with a reason and duration. Access is immediate, time-limited, logged, shown
                to the practice owner as a banner, and revocable by the owner.
              </p>
            </div>
            <div>
              <h4>6. Evidence-first intake and triage</h4>
              <p>
                Intake review shows each extracted value with the exact source quote. Missing, conflicting,
                expired or unsupported values become <span className="chip chip-review">REVIEW</span>. Message triage
                shows which deterministic M1 rule fired and never auto-replies; the classifier can miss red flags,
                and the Evaluation page reports those misses honestly.
              </p>
            </div>
            <div>
              <h4>7. Sample values are not approved</h4>
              <p>
                Every threshold, deadline and legal-style rule value is a sample from{" "}
                <span className="mono">config/demo.yaml</span> and is labeled{" "}
                <strong>{config?.demo?.unapproved_label}</strong>. This demo is not a compliance claim.
              </p>
            </div>
            <div>
              <h4>8. No advice, no PHI</h4>
              <p>
                The software never gives nutrition advice and never replies with clinical content. Synthetic
                data only: no real patients, providers or payers. Automated patient-facing text is limited to
                the fixed portal notification and fixed emergency notice template.
              </p>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
