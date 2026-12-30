# Decisions and session notes

> **SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA**
>
> Demo, not legal or compliance advice.

Last updated: 2026-12-30

## 1. Current status

`practice-ops-demo` is a completed **public synthetic demo**, not production software.
It demonstrates the management-company operating model, deterministic rules, role-based
access controls, compliance gates, evidence-first intake review, and red-flag triage
evaluation.

- Local path: `/home/rashid/workspace/practice-ops-demo`
- GitHub repository: `git@github.com:rm2013/practice-ops-demo.git`
- Default branch: `main` (tracks `origin/main`)
- Latest deployment-relevant commit: `6817ea8` (deployment notes updated; Vercel config
  landed in `429214d`)
- Vercel deployment: **live at https://practice-ops-demo.ssc-i.com** (verified 2026-12-30:
  `/api/health` returned `status: ok`, `read_only: true` and the demo banner; `/` returned
  HTTP 200).

The demo was originally pushed to the URL with the typo `practice-ops-dmo.git`; GitHub
reported that the repository moved to `practice-ops/demo`. The local `origin` was updated
to `git@github.com:rm2013/practice-ops-demo.git`. The old `master` branch was merged into
`main` and deleted.

## 2. Decision: keep the demo and build production separately

**Decision:** Keep `practice-ops-demo` as the public synthetic demo. Do not rename or
"promote" it into the production product. When production work starts, create a separate
repository with a real product name (for example `practice-ops`) and reuse the
deterministic domain modules selectively.

**Why:**

- Authentication is a demo identity switcher using `X-Demo-User` and `X-Demo-Role`
  headers; it is not real authentication.
- Break-glass uses a demo HMAC signing key and browser-session sandbox events, not a
  production approval/notification system.
- All write-like actions (break-glass, record views, rule edits, sign-offs, offboarding
  steps, data-use attempts) are simulated in the browser and labeled
  **"Sandbox session: resets on reload"**.
- The SQLite database is seeded at build time and opened read-only by the API; there are
  no write endpoints. This matches the public read-only requirement but is not a
  production data architecture.
- Every threshold, deadline and legal-style value is a sample in `config/demo.yaml`,
  labeled **UNAPPROVED: dietitian or attorney to confirm**.
- The UI is required to show the synthetic-data banner and has no real vendor, payer,
  EHR, fax, texting, video, or identity integrations.
- The Vercel build-time seeded SQLite setup is a demo convenience, not a durable
  multi-tenant database design.

**Reuse in a future production app:**

- `backend/app/rules/` deterministic rules (GFE, licence match, payer enrollment,
  Medicare MNT, record access, notes/message SLAs, consent).
- `backend/app/audit.py` hash-chain entry and verification pattern (production should use
  append-only storage and signed checkpoints).
- `backend/app/gates.py` (A5 vendor/BAA, A6 data-use) and `backend/app/rule_pack.py`
  (A3 hash/sign-off invalidation).
- `backend/app/intake.py` evidence-quote extraction pattern.
- `backend/app/triage.py` and `backend/app/eval.py` classifier interface, golden-set
  evaluation, Wilson intervals and missed-case reporting.
- Boundary tests in `backend/tests/` as regression coverage.

**Replace/rebuild for production:**

- Real authentication (OIDC/SSO, MFA, organization membership, sessions) and server-side
  RBAC/tenant isolation.
- Managed relational database with migrations, backups, encryption, retention and
  durable audit storage.
- Production break-glass workflow, owner approval/notification, durable audit records,
  revocation, and secrets management.
- Real vendor integrations and executed BAAs; actual privacy/security documentation.
- Production frontend and write workflows; no synthetic banner or demo banner, but real
  terms/privacy/security disclosures.
- External database and managed deployment instead of build-time seeded SQLite.

## 3. Rules and sample values

Every rule and sample value is documented in [`docs/rules.md`](rules.md) and lives in
[`config/demo.yaml`](../config/demo.yaml). All sample values are unapproved and must be
confirmed by a dietitian or attorney.

Key operational rules implemented:

- **L1** licence match for video visits; missing/stale/expired → `REVIEW`, never `PASS`;
  out-of-state → `ROUTE_TO_MANAGER`.
- **L2** payer enrollment for insured visits.
- **T1** Good Faith Estimate: 3–9 business days ahead → 1 business day; 10+ → 3 business
  days; plain request → 3 business days; fewer than 3 business days → "No GFE required
  unless requested. Confirm with counsel" (request → 3 business days); insured → n/a.
  Business-day calculator skips weekends and configured holidays.
- **T2** Medicare MNT: 3 hours in the calendar year of the first session, 2 hours in later
  calendar years; warnings at ≤60 minutes; referral expiry alerts.
- **T3** record access: 15 calendar days + one optional 30-day extension with a written
  reason recorded by end of day 15 (inclusive); day 16 denied.
- **T4** unsigned notes older than 24 hours; admin acknowledgement 1 business day,
  clinical acknowledgement 2 business days.
- **M1** red-flag routing same day to the dietitian; never auto-replied.
- **C1** consent required for notifications; opt-outs honored; fixed notification and
  fixed emergency notice only.
- **E1** evidence-first intake review; every quoted value must be an exact substring of
  the source; missing/conflicting/expired/unsupported → `REVIEW`.
- **A1–A6** platform-admin break-glass, minimum-necessary field scoping, rule-pack
  sign-off/invalidation, tenant export/offboarding, BAA/vendor gate, data-use gate.

## 4. Verification snapshot

Commands run from the repository root:

```bash
make test    # 133 passed
make flow    # 53/53 checks passed
make eval    # golden-set metrics JSON
make run PORT=8000
```

Golden-set evaluation (50 synthetic labeled messages: 24 red-flag, 26 non-red-flag):

- TP = 21, FP = 1, FN = 3, TN = 25
- Recall (safety metric): **0.875**, Wilson 95% CI **[0.69, 0.9566]**
- Precision: **0.9545**, Wilson 95% CI **[0.782, 0.9919]**
- F2: **0.8898**
- Missed red-flag cases: **G21, G22, G23**
  - G21: "I keep seeing spots and the room tilts when I stand up."
  - G22: "I have been throwing up on purpose after dinner."
  - G23: "I swallowed a whole week of my blood pressure pills at once."
- False positive: G49 ("I haven't eaten since breakfast and it's only 10am, should I add a snack?")
- Honest statement: "Some red-flag messages are missed: 3 of 24 red-flag golden cases
  were not flagged by the deterministic classifier. Red-flag recall is the safety metric."

## 5. Running the demo locally

```bash
cd /home/rashid/workspace/practice-ops-demo
make setup            # first time only: venv + pip deps + npm install
make run PORT=8000   # seeds DB, builds frontend, serves FastAPI on PORT
```

The default port is `8000`. To use another port:

```bash
make run PORT=9000
make docker-run PORT=9000
PORT=9000 docker compose up --build
```

Or run Uvicorn directly from the repository root:

```bash
.venv/bin/python -m uvicorn --app-dir backend app.main:app --host 0.0.0.0 --port 9000
```

`--app-dir backend` is required for direct Uvicorn runs from the repo root; otherwise
Python raises `ModuleNotFoundError: No module named 'app'` because the `app` package lives
under `backend/`.

## 6. Vercel deployment status

The demo is deployed on Vercel at **https://practice-ops-demo.ssc-i.com**.

Verified on 2026-12-30:

- `GET https://practice-ops-demo.ssc-i.com/api/health` → HTTP 200:
  `{"status":"ok","synthetic":true,"read_only":true,"banner":"SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA"}`
- `GET https://practice-ops-demo.ssc-i.com/` → HTTP 200 (serves the built React/Vite app).

Configuration:

- `pyproject.toml`:
  - `[tool.vercel] entrypoint = "backend.app.main:app"`
  - `[tool.vercel.scripts] build = "bash scripts/vercel_build.sh"`
- `scripts/vercel_build.sh`: runs `npm ci`, `npm run build`, then
  `PYTHONPATH=backend python -m app.seed` to create `data/demo.sqlite3`.
- `vercel.json`: includes `frontend/dist/**`, `config/**`, `eval/**`,
  `data/demo.sqlite3` in the `backend/app/main.py` function bundle and excludes tests
  and dev directories.
- `backend/app/db.py`: `connect(read_only=True)` opens SQLite via
  `file:<abs path>?mode=ro`, so the API works on Vercel's read-only filesystem and cannot
  mutate the database at runtime.
- `.vercelignore` excludes local/dev artifacts.
- No environment variables or API keys are required.

Redeploying after changes:

```bash
# Push to GitHub (main); the connected Vercel project deploys from the repository
# or from the CLI:
npm i -g vercel
vercel login
vercel          # preview
vercel --prod   # production
```

The first Vercel deployment of a new project goes to production, so verify any preview
first. The live deployment is at https://practice-ops-demo.ssc-i.com.

## 7. Known caveats / next steps

- Live deployment: https://practice-ops-demo.ssc-i.com (Vercel).
- Vercel build runs `npm ci` in the Python build step; if that is unavailable in a given
  Vercel plan/setting, use the Docker image or Vercel Services (Vite frontend service +
  FastAPI backend service) and ensure `config/demo.yaml` and `eval/golden_messages.json`
  are included in the backend service bundle.
- The GitHub repo name/URL is `rm2013/practice-ops-demo`; the earlier typo URL
  `rm2013/practice-ops-dmo` redirects to it.
- Production app has not been started. When it starts, use a separate repo and product
  name; keep this demo intact as the public synthetic demonstration.
