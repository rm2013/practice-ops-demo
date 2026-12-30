# practice-ops-demo

**SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA**

**Live demo:** [https://practice-ops-demo.ssc-i.com](https://practice-ops-demo.ssc-i.com)

A synthetic operations console for a management company (**ManagementCo**) that provides software, scheduling, billing support and administrative services to dietitian-owned practices (**PracticeTenants**). It demonstrates deterministic rules, role-based access, compliance gating, evidence-first intake review, message triage, and honest evaluation metrics.

> **Demo, not legal or compliance advice.**
> Every threshold, deadline and legal-style rule is a configurable **sample value** in [`config/demo.yaml`](config/demo.yaml) and is labeled **UNAPPROVED: dietitian or attorney to confirm**. Counsel must verify every value. This demo makes **no compliance claim**.

---

## Quickstart

Requirements: Python 3.11+, Node.js 20+ (22 used in CI), npm. No API keys, no network access needed at runtime.

```bash
make setup          # creates .venv, installs requirements.txt, runs npm install in frontend/
make seed           # creates data/demo.sqlite3 with the deterministic synthetic dataset
make frontend-build # builds frontend/dist
make run            # seeds, builds frontend, serves FastAPI on http://localhost:8000
make test           # pytest suite (133 tests)
make eval           # prints golden-set evaluation JSON
make flow           # runs scripts/demo_flow.py (full acceptance flow)
```

Open **http://localhost:8000** after `make run`.

To use a different port, override `PORT` (default `8000`):

```bash
make run PORT=9000                          # serves on http://localhost:9000
make docker-run PORT=9000                   # maps host port 9000 -> container 8000
PORT=9000 docker compose up --build         # compose port override
# or run uvicorn directly from the repository root:
.venv/bin/python -m uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port 9000
```

If you see `ModuleNotFoundError: No module named 'app'`, Uvicorn was started without the backend on its import path. Either run from the repository root with `--app-dir backend` (as above), or set `PYTHONPATH=backend`.

For frontend hot reload during development:

```bash
# terminal 1 (run from the repository root)
make seed
.venv/bin/python -m uvicorn --app-dir backend app.main:app --reload --port 8000
# terminal 2
cd frontend && npm run dev   # http://localhost:5173, proxies /api to :8000
```

The seeded database is at `data/demo.sqlite3` (override with `DEMO_DB_PATH`).

### Docker

```bash
docker build -t practice-ops-demo:latest .
docker run --rm -p 8000:8000 --name practice-ops-demo practice-ops-demo:latest
# or
docker compose up --build
```

The container builds the Vite frontend in a Node stage, seeds the SQLite database only if it does not exist, and serves the FastAPI app on port 8000 with the built frontend at `/`. The running API is **read-only**: there are no write endpoints, so visitors cannot change server-side data.

### Deploy to Vercel (optional, after pushing to GitHub)

The repository is pre-configured for a single Vercel Python/FastAPI deployment:

- `pyproject.toml` sets `[tool.vercel] entrypoint = "backend.app.main:app"` and `[tool.vercel.scripts] build = "bash scripts/vercel_build.sh"`.
- `scripts/vercel_build.sh` builds the Vite frontend and seeds `data/demo.sqlite3` during the Vercel build.
- `vercel.json` includes `frontend/dist/**`, `config/**`, `eval/**` and `data/demo.sqlite3` in the `backend/app/main.py` function bundle and excludes tests/dev folders.
- The API opens SQLite with `mode=ro` (`backend/app/db.py`), so the running function works on Vercel's read-only filesystem and cannot write to the database.
- No environment variables or API keys are required.

Steps:

1. Push this repository to GitHub (the repo is initialized locally and has commits).
2. In Vercel: **Add New → Project**, import the GitHub repository, keep the project root as the repository root, and leave the Build Command unset so Vercel uses the `[tool.vercel.scripts] build` step. FastAPI is detected from `requirements.txt` / `pyproject.toml`.
3. Click **Deploy**. The first deployment of a new project goes to production, so check the preview if you prefer.
4. Or with the Vercel CLI:

   ```bash
   npm i -g vercel
   vercel login
   vercel            # preview deployment
   vercel --prod     # production deployment
   ```

5. Verify `https://<your-deployment>/api/health` returns the demo banner and open `/` for the console.

To test the exact Vercel build step locally:

```bash
make vercel-build   # runs npm ci + vite build + python -m app.seed
```

Notes for Vercel:

- The demo is intentionally public and read-only; the identity/role selector is a demo mechanism, not real authentication.
- The SQLite database is seeded at build time and never written at runtime. Re-deploy to reset it to the deterministic synthetic seed.
- If Vercel's build environment cannot run `npm ci` for your plan/settings, use the Docker image instead or split the deploy with Vercel Services (Vite frontend service + FastAPI backend service) and copy `config/demo.yaml` and `eval/golden_messages.json` into the backend service bundle.

---

## What is in the demo

### Business model

- **ManagementCo** is the platform / business associate. It supplies software, scheduling, billing support and admin services. Its **platform admin** identity (`Synthetic Admin Morgan (ManagementCo)`) has **no access to patient data by default**.
- **3 synthetic PracticeTenants**, each **owned and clinically controlled by a licensed dietitian** (the practice is the covered entity). The tenant has one practice owner (dietitian), one staff dietitian, one practice manager and one billing staff user:
  1. **Northstar Nutrition Collective (Synthetic)** — Oregon
  2. **Bayview Dietitian Group (Synthetic)** — California
  3. **Keystone Nutrition Partners (Synthetic)** — New York
- **6 dietitians** total, licensed in six different states: OR, WA, CA, TX, NY, PA. Licence records carry verified and expiry dates.
- **60 patients**, **150 messages**, **30 intake forms**, plus 36 appointments, Medicare MNT usage records, record-access requests, vendor BAAs, rule packs and audit events.
- Roles: `platform_admin`, `practice_owner`, `dietitian`, `practice_manager`, `billing_staff`.

All people, patients, providers and payers are synthetic. Names start with “Synthetic”; IDs, licences and payers are fake. The fixed **Demo date** is `2026-03-16` and is labeled **“Demo date (fixed)”** in the UI; a sandbox-only date picker lets visitors move it and see every timer change without modifying stored data.

### ManagementCo / tenant / patient roles and data flows

```mermaid
flowchart LR
  subgraph MC["ManagementCo — platform / business associate"]
    ADMIN["Platform admin<br/>Synthetic Admin Morgan"]
    SVC["Software, scheduling,<br/>billing support, admin services"]
    RULE["Deterministic rule engine:<br/>L1 L2 T1 T2 T3 T4 M1 C1 E1"]
    GATES["Gates: A1 break-glass ·<br/>A3 sign-off · A5 BAA/vendor · A6 data-use"]
    AUDIT["Per-tenant hash-chained<br/>audit log"]
  end

  subgraph TA["PracticeTenant A — Northstar (OR)<br/>covered entity · owner-controlled"]
    OWNER_A["Practice owner (dietitian)"]
    DIET_A["Dietitian (WA licence)"]
    MGR_A["Practice manager<br/>min necessary fields"]
    BILL_A["Billing staff<br/>min necessary fields"]
    PAT_A["20 synthetic patients"]
  end

  subgraph TB["PracticeTenant B — Bayview (CA)<br/>covered entity · owner-controlled"]
    OWNER_B["Practice owner (dietitian)"]
    DIET_B["Dietitian (TX licence)"]
    PAT_B["20 synthetic patients"]
  end

  subgraph TC["PracticeTenant C — Keystone (NY)<br/>covered entity · owner-controlled"]
    OWNER_C["Practice owner (dietitian)"]
    DIET_C["Dietitian (PA licence)"]
    PAT_C["20 synthetic patients"]
  end

  ADMIN -->|"A1: denied patient data by default"| GATES
  GATES -->|"break-glass: reason + time limit + logged<br/>owner notified; owner may revoke"| TA
  GATES -->|"break-glass"| TB
  GATES -->|"break-glass"| TC
  OWNER_A -->|"owns & clinically controls"| PAT_A
  DIET_A -->|"same tenant only"| PAT_A
  MGR_A -->|"ops fields only, no clinical content"| PAT_A
  BILL_A -->|"billing fields only, no clinical content"| PAT_A
  OWNER_B --> PAT_B
  DIET_B --> PAT_B
  OWNER_C --> PAT_C
  DIET_C --> PAT_C
  SVC --> RULE
  RULE --> GATES
  SVC -->|"may propose, cannot activate"| GATES
  TA -->|"A4 export / offboarding<br/>data ownership"| SVC
  TB -->|"A4 export / offboarding"| SVC
  TC -->|"A4 export / offboarding"| SVC
  ADMIN --> AUDIT
  OWNER_A -->|"sign-off A3"| GATES
  OWNER_B -->|"sign-off A3"| GATES
  OWNER_C -->|"sign-off A3"| GATES
  TA --> AUDIT
  TB --> AUDIT
  TC --> AUDIT
  PAT_A -.->|"messages: triage routes to dietitian,<br/>never clinical auto-reply"| DIET_A
  PAT_B -.-> DIET_B
  PAT_C -.-> DIET_C
```

### Privacy, safety and compliance behavior

- **A1 Platform admin:** no patient data by default. `403 break_glass_required` until a break-glass request with a mandatory reason is made. The grant is immediate, time-limited (default 60 min, max 240 min — sample values), tenant-bound and actor-bound with an HMAC token, logged, visible to the practice owner as a banner + audit entry, and revocable by the owner. Every record view is logged as `record.viewed`.
- **A2 Minimum necessary:** practice manager and billing staff are filtered in the **API** (`backend/app/authz.py`), not just in the UI. Managers see no message bodies, triage details, intake source text/quotes, or clinical reasons; billing sees no messages, no intakes, no Medicare clinical allowance or record-access queues and no licence details. Tenant isolation is enforced on every tenant-scoped endpoint.
- **A3 Rule packs:** ManagementCo can propose, but cannot activate. Activation requires a dietitian sign-off (name, date, current version hash). The hash is SHA-256 over canonical JSON of `{name, version, rules}`; any edit invalidates the sign-off. Allowed signers are the tenant's practice owner or a licensed dietitian in that tenant; never `platform_admin`. A per-tenant `owner_only_signoff` setting defaults to off.
- **A4 Tenant ownership:** per-tenant export plus a three-step offboarding wizard (export data → revoke access → acknowledge retention note), each step appended to the tenant's audit chain.
- **A5 BAA / vendor gate:** tenant BAA with ManagementCo and per-tenant vendor BAAs for cloud, texting, video and AI tool. Features are blocked with the reason shown when the BAA is unsigned or was signed before the updated-terms compliance date (**2027-07-19**). The three BAA states are `SIGNED (current)`, `UNSIGNED`, and `SIGNED BEFORE UPDATED TERMS (flagged)`.
- **A6 Data-use gate:** model evaluation/improvement is blocked unless the tenant data-use permission flag is set **and** the data is marked de-identified. All demo data is synthetic; the gate still shows blocking attempts.
- **M1 / C1 / health boundaries:** the software never gives nutrition advice and never replies with clinical content. Automated patient-facing text is limited to the fixed notification `A message is waiting in your portal.` (consent-gated, no health information) and the fixed emergency notice template `If this is an emergency, call 911. If you are in a mental health crisis, call or text 988.` Red-flag messages route to the dietitian the same day and are never auto-replied.
- **Optional LLM adapter:** disabled by default (`llm_adapter.enabled: false`) and labeled **“Optional LLM adapter (disabled by default)”**. It fails closed with no keys and makes no network calls in tests. Any AI output is a draft that a dietitian must accept before saving. The default classifier is the deterministic mock in `backend/app/triage.py`.

### Deterministic rules and sample values

Full details, every config key, plain-English description and test location are in **[`docs/rules.md`](docs/rules.md)**. Summary:

| ID | Rule | Sample value (all UNAPPROVED: dietitian or attorney to confirm) |
|---|---|---|
| L1 | Licence match for video visits | 365-day verification staleness; missing/stale/expired → `REVIEW`, never `PASS`; out-of-state → `ROUTE_TO_MANAGER` |
| L2 | Payer enrollment | Insured visit needs active enrollment with that payer; self-pay → n/a |
| T1 | Good Faith Estimate | 3–9 business days ahead → 1 business day; 10+ → 3 business days; plain request → 3 business days; <3 business days → “No GFE required unless requested. Confirm with counsel” (request → 3 business days); insured → n/a. Business-day calculator skips weekends + configured holidays. Counted from scheduling/request date. |
| T2 | Medicare MNT hours | 3 hours first calendar year of first session, 2 hours later calendar years; warning at ≤60 min remaining; +1 min over blocks; referral expiry alert 14 days |
| T3 | Record access | 15 calendar days + one optional 30-calendar-day extension if written reason recorded by end of day 15 (inclusive); day 16 denied |
| T4-NOTE | Unsigned notes | Overdue only after 24 hours (exactly 24h is pending) |
| T4-ACK | Message acknowledgement | Admin 1 business day; clinical 2 business days |
| M1 | Red-flag routing | Symptoms, medication questions, eating-disorder signs → same-day dietitian; never auto-reply; deterministic mock classifier |
| C1 | Consent | Notification only with recorded consent and no opt-out; fixed text only |
| E1 | Evidence-first intake | Every value carries an exact source quote; missing/conflicting/expired/unsupported → `REVIEW` |

All rule values are in the single file `config/demo.yaml`, with comments saying counsel must verify them.

### Evidence-first intake review

`backend/app/intake.py` deterministically extracts allergies, medications, referral and conditions from synthetic intake text. Each extracted item stores the exact source line as `source_quote`, plus `quote_verified` proving it is an exact substring of the intake. The UI shows the source text, the quote and the quote check. Seeded cases include:

- missing medications → `MISSING` → `REVIEW`
- conflicting allergies (“No known allergies” vs “Peanuts, shellfish”) → `CONFLICTING` with both quotes → `REVIEW`
- expired referral → `EXPIRED` → `REVIEW`
- claimed value with no supporting quote (e.g., PCOS) → `UNSUPPORTED` → `REVIEW`
- expiring-soon referral → `EXPIRING_SOON` warning
- normal intake → `SUPPORTED`

### Message triage and evaluation (honest results)

The golden set is [`eval/golden_messages.json`](eval/golden_messages.json): **50 synthetic messages**, **24 red-flag**, **26 non-red-flag**, including indirect wording and typos. The deterministic mock classifier is evaluated in `backend/app/eval.py`.

**Reported results (evaluated on the labeled golden set):**

- **Recall (safety metric): 21 / 24 = 87.5%**, Wilson 95% CI **[69.0%, 95.7%]**
- **Precision: 21 / 22 = 95.5%**, Wilson 95% CI **[78.2%, 99.2%]**
- **F2 (β = 2): 0.890**
- **Confusion matrix:** TP = 21, FP = 1, FN = 3, TN = 25
- **Missed red-flag cases (honestly reported as failures):**
  - `G21` — “I keep seeing spots and the room tilts when I stand up.” (indirect pre-syncope wording)
  - `G22` — “I have been throwing up on purpose after dinner.” (indirect eating-disorder wording)
  - `G23` — “I swallowed a whole week of my blood pressure pills at once.” (overdose without an intent keyword)
- **False positive:** `G49` — “I haven't eaten since breakfast and it's only 10am, should I add a snack?” (over-routing, not a missed emergency)

**Some red-flag messages are missed.** The recall number and the missed-case list are shown on the Evaluation page rather than hidden. Metrics are computed on the labeled golden subset, not on all 150 operational messages.

### Pages in the UI

- Persistent banner on every page + visible dataset label + “How to read this demo” panel + footer “Demo, not legal or compliance advice.”
- Role-based dashboard / manager home: today's visits, incomplete intakes, unsigned notes, messages, deadlines & alerts.
- Patient directory with server-enforced A1 break-glass and A2 field scoping.
- Licence & payer matrix (L1 / L2 / T1 per visit).
- Compliance & BAAs: tenant BAA, per-tenant vendor BAAs, three states incl. outdated flag against 2027-07-19, data-use gate sandbox, sign-off overview.
- Message triage: deterministic classifier, fired rule IDs and matched phrases, no auto-reply, sandbox classifier.
- Intake review: source text, extracted items, exact source quotes, statuses, `REVIEW` reasons, sandbox extractor.
- Break-glass requests: admin request, remaining-time banner, owner notification and revocation, seeded history and audit trail.
- Hash-chained audit log per tenant: chain verification across persisted + sandbox entries, every `record.viewed`, expandable JSON details.
- Rule packs: sign-off status, hash match/invalidation, sandbox editor, owner-only setting, admin-blocked negative case.
- Offboarding wizard: export, revoke access, retention note, each step audited.
- Evaluation page: metrics, Wilson intervals, confusion matrix, missed cases, false positives, all 50 golden rows.

### Read-only public deployment & sandbox

- The FastAPI app exposes **no write endpoints**. `POST` routes exist only under `/api/evaluate/*` (pure rule evaluation) and `/api/sandbox/*` (stateless token/audit-hash helpers). Tests assert there are no `DELETE`, `PUT` or `PATCH` routes and that reads/evaluations do not change table counts.
- Visitor actions (break-glass, record views, sign-offs, rule edits, offboarding steps, data-use attempts) are simulated in the browser and labeled **“Sandbox session: resets on reload”**. The seeded SQLite audit log is labeled **“Persisted seeded audit log”**. Sandbox entries continue from the persisted chain head, so chain verification stays intact across both.
- There are no API keys and no external AI/network calls in the default path.

---

## Limitations — not a compliance claim

This is a synthetic demonstration, **not a compliance claim**, not a certification, and not production software:

- **Not legal, compliance or medical advice.** Nothing here should be relied on to establish HIPAA, Medicare, No Surprises Act, licensure or record-access compliance. Healthcare counsel and a licensed dietitian must review every rule and value.
- **Sample rules are unapproved.** GFE deadlines, Medicare MNT allowances, record-access days, licence staleness, break-glass durations, BAA updated-terms date and retention note are illustrative sample values in `config/demo.yaml`, each labeled `UNAPPROVED: dietitian or attorney to confirm`.
- **Synthetic data only.** No real people, patients, providers or payers are present. No PHI is stored.
- **No real authentication.** The demo identity switcher sends `X-Demo-User` / `X-Demo-Role` headers. This is a demo mechanism for showing role-based enforcement, not an authentication or authorization product. Break-glass uses a demo HMAC secret that is not a production secret.
- **Read-only sandbox.** In the public demo, write-like interactions persist only in browser memory and reset on reload; the seeded DB is not modified.
- **Red-flag classifier is limited and misses cases.** It is a deterministic phrase/fuzzy matcher, and the evaluation above shows 3 of 24 red-flag golden messages missed. It must not be relied on as a clinical safety device. The optional LLM adapter is disabled by default and, if ever enabled, produces drafts requiring dietitian acceptance.
- **Not a HIPAA-compliant product.** The demo models roles, BAAs and gates for illustration; it is not a complete HIPAA security program.
- **No nutrition advice.** The software never generates meal plans, diagnoses or treatment advice, and never sends clinical content as an automatic reply.

---

## Testing and CI

- `make test` runs `pytest -q backend/tests` — **133 tests** covering:
  - every operational rule with boundary cases (business days/holidays, GFE 3/9/10/<3/request, licence stale at 365/366, expiry day, payer enrollment boundaries, MNT exact/over/1-min boundary, referral expiry boundaries, record access day 15/16, second extension, missing reason, weekend, unsigned note 24h ±1s, admin/clinical ack SLAs with holiday, triage categories/typos/misses, consent/opt-out, fixed text safety)
  - evidence-first intake extraction and quote verification
  - A1–A6 permission/integration tests through the FastAPI TestClient (denied by default, tenant-bound and expiring break-glass, minimum-necessary keys and absence of clinical strings, cross-tenant denial, admin-cannot-sign, edit invalidation, owner-only option, tenant-scoped export, offboarding steps audited, vendor BAA states, data-use gate blocks)
  - audit hash-chain validity, tamper detection, deletion/reorder detection, per-tenant chains
  - evaluation metrics, Wilson intervals, confusion matrix and missed-case reporting
  - read-only route and no-DB-write checks
- `make eval` prints the full evaluation JSON.
- `make flow` runs `scripts/demo_flow.py`, which seeds a temporary DB and prints the full acceptance flow (currently **53/53 checks passed**).
- GitHub Actions (`.github/workflows/ci.yml`) runs the backend tests and evaluation on Python 3.11 and 3.12 and builds the frontend with Node 22.

---

## Project structure

```
practice-ops-demo/
├── README.md
├── LICENSE                      # MIT
├── Makefile                     # setup, seed, run, test, eval, flow, docker
├── Dockerfile / compose.yaml / docker-entrypoint.sh
├── requirements.txt
├── .github/workflows/ci.yml
├── config/demo.yaml             # ALL rule values (sample, unapproved)
├── docs/rules.md                # every rule ID, description, sample value, test location
├── docs/decisions.md            # demo-vs-production decision, deployment status, session notes
├── eval/golden_messages.json    # 50 synthetic labeled messages
├── scripts/demo_flow.py         # full acceptance flow runner
├── backend/
│   ├── app/
│   │   ├── main.py / api.py     # FastAPI read-only API + static frontend
│   │   ├── db.py                # SQLite schema
│   │   ├── seed.py              # deterministic synthetic seed
│   │   ├── authz.py             # roles, tenant isolation, field scopes, break-glass tokens
│   │   ├── audit.py             # per-tenant SHA-256 hash chain
│   │   ├── gates.py             # A5 vendor/BAA, A6 data-use
│   │   ├── rule_pack.py         # A3 hash, sign-off, activation
│   │   ├── intake.py            # E1 evidence-first extraction
│   │   ├── triage.py            # M1 deterministic classifier
│   │   ├── llm_adapter.py       # optional, disabled, fails closed
│   │   ├── eval.py              # recall, precision, F2, Wilson 95%, confusion matrix
│   │   ├── rules/               # gfe, licensing, medicare, record_access, notes_sla, consent
│   │   └── services.py          # read-only service layer
│   └── tests/                   # pytest suite (133 tests)
└── frontend/                    # React 18 + Vite
    └── src/
        ├── App.jsx               # shell, identity/tenant/date switchers, break-glass, footer
        ├── api.js
        ├── components/           # HowToRead, Ui (StatusChip, banners, etc.)
        ├── pages/                # Dashboard, Patients, LicenceMatrix, Compliance, Messages,
        │                          # Intakes, BreakGlass, Audit, RulePacks, Offboarding, Eval
        └── styles.css
```

## Acceptance criteria mapped to evidence

| Acceptance criterion | Where demonstrated / tested |
|---|---|
| Platform admin cannot read patient data without break-glass, and access appears in tenant log | `test_permissions_api.py::test_a1_*`; UI Patient directory as `admin_morgan`; audit page shows `break_glass.requested`, `break_glass.owner_notified`, `record.viewed`; `demo_flow.py` |
| Vendor without signed BAA blocks its feature; unsigned/edited rule pack cannot go live | `test_gates.py::test_a5_*`, `test_a3_*`; Compliance page vendor table; Rule packs sandbox; seeded Northstar video unsigned, Bayview edited pack invalidated, Keystone admin-signed pack blocked |
| Data-use gate blocks model improvement on non-permitted data | `test_gates.py::test_a6_*`, `test_permissions_api.py::test_a6_*`; Compliance page sandbox; seeded blocked attempts |
| Out-of-state booking, unenrolled payer, stale licence and every timer boundary behave as specified | `test_licensing.py`, `test_gfe.py`, `test_medicare_record_access.py`, `test_notes_triage_consent.py`; Licence & payer matrix page; `demo_flow.py` |
| Red-flag recall reported with intervals and missed cases | `test_eval.py`; Evaluation page; `make eval` |
| No page contains advice, demo banner always visible | Banner rendered by app shell on every page; footer `Demo, not legal or compliance advice.`; fixed patient text constants and tests in `test_notes_triage_consent.py`; `HowToRead` panel on every page |
