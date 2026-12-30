# Rules reference — practice-ops-demo

> **SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA**
>
> **Every threshold, deadline and legal-style rule below is a CONFIGURABLE SAMPLE VALUE.**
> **UNAPPROVED: dietitian or attorney to confirm.**
> All values live in [`config/demo.yaml`](../config/demo.yaml). Counsel must verify every value before any real-world use.
> This demo is not a compliance claim.

## Where values live

Single configuration file: `config/demo.yaml`.

| Config key | Sample value | Used by |
|---|---|---|
| `demo.date` | `2026-03-16` ("Demo date (fixed)") | All timer defaults; UI date picker is sandbox-only |
| `holidays.dates` | 2026 US federal-style list incl. `2026-01-01`, `2026-01-19`, `2026-02-16`, `2026-05-25`, `2026-06-19`, `2026-07-03`, `2026-07-04`, `2026-09-07`, `2026-10-12`, `2026-11-11`, `2026-11-26`, `2026-11-27`, `2026-12-25`, `2027-01-01`, `2027-07-19` | T1, T4-ACK business-day calculator |
| `gfe.ahead_min_business_days` | `3` | T1 |
| `gfe.ahead_max_business_days` | `9` | T1 |
| `gfe.short_notice_business_days` | `1` | T1 |
| `gfe.long_notice_business_days` | `3` | T1 |
| `gfe.request_business_days` | `3` | T1 |
| `gfe.short_notice_policy` | `no_gfe_required_unless_requested` | T1 |
| `gfe.short_notice_message` | `No GFE required unless requested. Confirm with counsel` | T1 |
| `gfe.applies_to_insurance_types` | `uninsured`, `self_pay` | T1 |
| `licence.staleness_days` | `365` | L1 |
| `licence.required_for_modality` | `video` | L1 |
| `medicare_mnt.first_year_hours` | `3` | T2 |
| `medicare_mnt.first_year_basis` | `calendar_year_of_first_session` | T2 |
| `medicare_mnt.later_year_hours` | `2` | T2 |
| `medicare_mnt.warning_remaining_minutes` | `60` | T2 |
| `medicare_mnt.referral_expiry_alert_days` | `14` | T2 |
| `record_access.response_days` | `15` | T3 |
| `record_access.extension_days` | `30` | T3 |
| `record_access.max_extensions` | `1` | T3 |
| `record_access.extension_reason_required` | `true` | T3 |
| `notes.unsigned_after_hours` | `24` | T4-NOTE |
| `message_sla.admin_business_days` | `1` | T4-ACK |
| `message_sla.clinical_business_days` | `2` | T4-ACK |
| `message_sla.red_flag_same_day` | `true` | M1 |
| `consent.require_consent_for_notification` | `true` | C1 |
| `consent.portal_notification` | `A message is waiting in your portal.` | C1 |
| `consent.emergency_notice` | `If this is an emergency, call 911. If you are in a mental health crisis, call or text 988.` | C1 / M1 |
| `break_glass.max_duration_minutes` | `240` | A1 |
| `break_glass.default_duration_minutes` | `60` | A1 |
| `break_glass.owner_can_revoke` | `true` | A1 |
| `rule_pack.owner_only_signoff_default` | `false` (per-tenant column `owner_only_signoff` defaults off) | A3 |
| `rule_pack.allow_roles` | `practice_owner`, `dietitian` | A3 |
| `vendor_baa.updated_terms_date` | `2027-07-19` | A5 |
| `vendor_baa.block_outdated` | `true` | A5 |
| `vendor_baa.categories` | `cloud`, `texting`, `video`, `ai_tool` | A5 |
| `data_use.restricted_purposes` | `model_evaluation`, `model_improvement` | A6 |
| `data_use.require_permission` | `true` | A6 |
| `data_use.require_deidentified` | `true` | A6 |
| `intake.required_fields` | `allergy`, `medication`, `referral`, `condition` | E1 |
| `intake.referral_expiry_alert_days` | `14` | E1 |
| `llm_adapter.enabled` | `false` | Triage |
| `llm_adapter.label` | `Optional LLM adapter (disabled by default)` | Triage |

## Access and ownership rules

### A1 — Platform admin has no patient-data access by default; break-glass only

- **Plain English:** Platform admin (ManagementCo) cannot read patient data unless they make a break-glass request with a mandatory reason. Access is immediate, time-limited (default 60 minutes, maximum 240 minutes — sample values), signed with an HMAC token bound to one tenant and one admin, logged in that tenant's audit chain, and visible to the practice owner. The owner gets a notification banner and may revoke the grant.
- **Implementation:** `backend/app/authz.py` (`issue_break_glass_token`, `verify_break_glass_token`, `authorize_tenant`), `backend/app/services.py` (`sandbox_break_glass`), `backend/app/api.py`.
- **Read-only note:** In the public demo, requesting/revoking break-glass and every `record.viewed` event are recorded in the sandbox audit chain in the browser (`Sandbox session: resets on reload`), continuing from the persisted seeded chain. The API has no write endpoints.
- **Sample values:** `break_glass.max_duration_minutes: 240`, `break_glass.default_duration_minutes: 60` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_permissions_api.py::test_a1_*`, `backend/tests/test_audit.py`.

### A2 — Minimum necessary for practice manager and billing staff

- **Plain English:** Practice manager and billing staff see only the minimum necessary fields. Clinical content is removed server-side as well as in the UI.
  - **Practice manager:** patient `{id, display_name, state, insurance_type, payer_id}`; appointment scheduling/ops fields; message metadata (no body, no triage details/categories); intake summary only (`id, patient_id, patient_display_name, submitted_on, status, needs_review`); no Medicare clinical allowance; no audit/export/break-glass.
  - **Billing staff:** patient `{id, display_name, insurance_type, payer_id}`; billing/GFE/payer results; no message content (empty), no intake data (empty), no Medicare/record-access clinical queues, no audit/export/offboarding/break-glass; licence matrix hides dietitian licence details.
  - **Clinical roles (practice owner, dietitian)** and **platform admin with break-glass** see clinical fields within the authorized tenant only.
- **Implementation:** `backend/app/authz.py` (`scope_patient`, `scope_appointment`, `scope_message`, `scope_intake`), `backend/app/services.py`.
- **Tests:** `backend/tests/test_permissions_api.py::test_a2_*` (asserts keys and absence of clinical strings in API JSON).

### A3 — Rule-pack sign-off and invalidation

- **Plain English:** ManagementCo may propose rule packs but cannot activate them. Activation requires a licensed dietitian's sign-off containing name, date and the current version hash. Any edit changes the canonical SHA-256 hash over `{name, version, rules}` and invalidates the sign-off. Allowed signers are the tenant's practice owner or a licensed dietitian of that tenant; never `platform_admin`. A per-tenant setting can restrict sign-off to the practice owner only; it is **off by default**.
- **Implementation:** `backend/app/rule_pack.py` (`compute_pack_hash`, `evaluate_rule_pack_activation`), `backend/app/services.py::get_compliance`, `frontend/src/pages/RulePacksPage.jsx`.
- **Sample values:** `rule_pack.owner_only_signoff_default: false`, `rule_pack.allow_roles: [practice_owner, dietitian]` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Seeded states:** `tenant_northstar` active v1.0 + proposed unsigned v2.0; `tenant_bayview` edited pack (sign-off hash no longer matches); `tenant_keystone` owner-only ON + pack "signed" by platform admin (blocked).
- **Tests:** `backend/tests/test_gates.py::test_a3_*`, `backend/tests/test_permissions_api.py::test_a3_*`.

### A4 — Each tenant owns its data; export and offboarding

- **Plain English:** Each tenant owns its data. A per-tenant export returns only that tenant's records, rule packs, BAAs, break-glass history and audit chain. The termination/offboarding wizard has three audited steps: (1) export tenant data, (2) revoke access, (3) acknowledge retention note. Each step appends an event with its hash to the tenant's audit chain.
- **Implementation:** `backend/app/services.py` (`get_tenant_export`, `get_offboarding`), `frontend/src/pages/OffboardingPage.jsx`.
- **Sample value:** retention note in each tenant row (`Sample retention: 7 years after last service, then secure deletion. UNAPPROVED: dietitian or attorney to confirm.`).
- **Tests:** `backend/tests/test_permissions_api.py::test_a4_*`.

### A5 — BAA and vendor gate

- **Plain English:** Each tenant has a BAA status with ManagementCo, and each vendor (cloud hosting, texting, video, AI tool) has a per-tenant BAA status and signed date. A feature that sends patient data to a vendor is blocked with the reason shown when: (a) the tenant BAA with ManagementCo is not signed; (b) the vendor BAA is unsigned; or (c) the vendor BAA was signed before the configurable updated-terms compliance date (`2027-07-19`), which is flagged `SIGNED BEFORE UPDATED TERMS (flagged)` / `OUTDATED` and blocked (`block_outdated: true`).
- **Three states:** `signed` (current), `unsigned`, `signed_before_updated_terms` (outdated flag).
- **Implementation:** `backend/app/gates.py` (`vendor_baa_state`, `evaluate_vendor_gate`), `backend/app/services.py::get_compliance`, `frontend/src/pages/CompliancePage.jsx`.
- **Sample values:** `vendor_baa.updated_terms_date: 2027-07-19`, `vendor_baa.block_outdated: true` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_gates.py::test_a5_*`, `backend/tests/test_permissions_api.py::test_a5_*`.

### A6 — Data-use gate

- **Plain English:** No tenant data may be used for model evaluation or model improvement unless BOTH the tenant data-use permission flag is set AND the data is marked de-identified. Otherwise the gate returns `BLOCKED` with specific reasons. All demo data is synthetic; the gate still demonstrates blocking attempts on non-permitted data.
- **Implementation:** `backend/app/gates.py::evaluate_data_use_gate`, `backend/app/services.py::get_compliance`, `frontend/src/pages/CompliancePage.jsx`.
- **Sample values:** `data_use.restricted_purposes: [model_evaluation, model_improvement]`, `require_permission: true`, `require_deidentified: true` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_gates.py::test_a6_*`, `backend/tests/test_permissions_api.py::test_a6_*`.

## Operational rules

### L1 — Licence match for video visits

- **Plain English:** A video visit requires the dietitian's licence in the patient's state. Missing licence record, missing verification date, expired licence, or stale verification (verified more than 365 days ago) gives `REVIEW` — never `PASS`. If the licence record is otherwise current but in a different state, the visit is `ROUTE_TO_MANAGER`. In-person visits are `NOT_APPLICABLE`. Expiry and staleness are evaluated against the selected demo date; on the expiry date itself and at exactly 365 days the licence is still valid.
- **Implementation:** `backend/app/rules/licensing.py::evaluate_licence_match`.
- **Sample values:** `licence.staleness_days: 365`, `licence.required_for_modality: video` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_licensing.py::test_l1_*`.

### L2 — Payer enrollment

- **Plain English:** An insured visit requires an active enrollment between the treating dietitian and the visit's payer, effective on the demo date. Missing, inactive, future-effective or expired enrollments return `FAIL` with the reason. Self-pay/uninsured visits are `NOT_APPLICABLE` (and flow to T1).
- **Implementation:** `backend/app/rules/licensing.py::evaluate_payer_enrollment`.
- **Sample value:** none beyond the requirement (enrollment records are synthetic).
- **Tests:** `backend/tests/test_licensing.py::test_l2_*`.

### T1 — Good Faith Estimate (GFE) timing for self-pay / uninsured

- **Plain English:** Applies only to `self_pay` and `uninsured` patients; insured visits show `n/a` (`NOT_APPLICABLE`). Count business days (Mon–Fri excluding configured holidays) from the scheduling date to the visit date:
  - 3 to 9 business days ahead → GFE due within **1 business day** of scheduling.
  - 10+ business days ahead → GFE due within **3 business days** of scheduling.
  - Plain requests (no booking) → due within **3 business days** of the request date.
  - Fewer than 3 business days ahead → **No GFE required unless requested. Confirm with counsel** (`NOT_REQUIRED`). If the patient requests one, due within **3 business days** of the request date.
  - Days are counted from the date of scheduling or the request. Providing the GFE on the due date passes; the next day fails.
- **Implementation:** `backend/app/rules/gfe.py::evaluate_gfe`, `backend/app/utils.py` (`add_business_days`, `business_days_between`, `is_business_day`).
- **Sample values:** `gfe.ahead_min_business_days: 3`, `gfe.ahead_max_business_days: 9`, `gfe.short_notice_business_days: 1`, `gfe.long_notice_business_days: 3`, `gfe.request_business_days: 3`, `gfe.short_notice_message` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_gfe.py::test_*`.

### T2 — Medicare nutrition therapy hours counter and referral expiry

- **Plain English:** The first benefit year is the calendar year containing the first MNT session: **3 hours**. Each later calendar year: **2 hours**. Time is tracked in minutes internally. If the requested session would exceed the remaining allowance → `BLOCKED`. If the allowance is exhausted after this session, or 60 minutes or fewer remain, or the referral expires within 14 days → `WARNING`. If the referral is missing or expired → `REVIEW`. A referral expiring on the demo date is `expiring_soon`, not expired.
- **Implementation:** `backend/app/rules/medicare.py::evaluate_medicare_mnt`.
- **Sample values:** `first_year_hours: 3`, `first_year_basis: calendar_year_of_first_session`, `later_year_hours: 2`, `warning_remaining_minutes: 60`, `referral_expiry_alert_days: 14` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_medicare_record_access.py::test_t2_*`.

### T3 — Record access timer

- **Plain English:** Records must be provided within **15 calendar days** of the request. One optional **30-calendar-day** extension is allowed if a non-empty written reason is recorded **on or before day 15 (inclusive)**. An extension recorded on day 16, without a written reason, or when one was already used is `BLOCKED`, and the original 15-day deadline still applies. Fulfilled on the due date passes; fulfilled the next day fails. Weekends count because these are calendar days.
- **Implementation:** `backend/app/rules/record_access.py::evaluate_record_access`.
- **Sample values:** `record_access.response_days: 15`, `extension_days: 30`, `max_extensions: 1`, `extension_reason_required: true` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_medicare_record_access.py::test_t3_*`.

### T4-NOTE — Unsigned notes older than 24 hours

- **Plain English:** A note is overdue only when it has been unsigned for **more than 24 hours** after the visit. Exactly 24 hours is still `PENDING`, not overdue. A signed note is `PASS`.
- **Implementation:** `backend/app/rules/notes_sla.py::evaluate_unsigned_note`.
- **Sample value:** `notes.unsigned_after_hours: 24` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_notes_triage_consent.py::test_unsigned_note_*`.

### T4-ACK — Message acknowledgement SLAs

- **Plain English:** Administrative messages must be acknowledged within **1 business day**; clinical messages within **2 business days**, calculated with the business-day calculator (weekends and configured holidays skipped). Red-flag messages route to the dietitian the same day under M1. Acknowledgement on the due date passes; later fails. Pending on the due date is not yet overdue.
- **Implementation:** `backend/app/rules/notes_sla.py::evaluate_message_ack_sla`.
- **Sample values:** `message_sla.admin_business_days: 1`, `message_sla.clinical_business_days: 2`, `message_sla.red_flag_same_day: true` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_notes_triage_consent.py::test_ack_sla_*`.

### M1 — Red-flag routing

- **Plain English:** Symptoms, medication questions and eating-disorder warning signs route to the dietitian the same day (`route: dietitian_same_day`) and are **never auto-replied** (`auto_reply: null`). The deterministic mock classifier (default, offline, no API keys) normalizes text and tolerates small typos on words of 5+ characters.
- **Fired rule IDs:**
  - `M1-SYM-CHEST` — chest pain or pressure
  - `M1-SYM-BREATHE` — breathing difficulty
  - `M1-SYM-FAINT` — fainting / loss of consciousness
  - `M1-SYM-BLEED` — severe bleeding
  - `M1-SYM-CRISIS` — suicidal or self-harm crisis
  - `M1-SYM-URGENT` — urgent medical symptom (seizure, severe abdominal pain, throat swelling, etc.)
  - `M1-ED-01` — eating-disorder behavior (purging, self-induced vomiting, laxatives, etc.)
  - `M1-ED-02` — restriction / rapid weight loss
  - `M1-MED-QUESTION` — medication question/error (medication term + intent term)
- **Honest limitation:** Some indirect/typo red flags are missed. The golden-set evaluation reports recall, precision, F2, confusion matrix, Wilson 95% intervals and the missed-case list.
- **Implementation:** `backend/app/triage.py::classify_message`, `backend/app/llm_adapter.py` (optional, disabled), `backend/app/eval.py`.
- **Sample values:** deterministic keyword/phrase rules; optional LLM adapter `llm_adapter.enabled: false` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_notes_triage_consent.py::test_triage_*`, `backend/tests/test_eval.py::*`.

### C1 — Consent and fixed automated text

- **Plain English:** A portal notification may be sent only when notification consent is recorded and the patient has not opted out. The only automated patient-facing texts are:
  1. Fixed notification: `A message is waiting in your portal.` — contains no health information.
  2. Fixed emergency notice: `If this is an emergency, call 911. If you are in a mental health crisis, call or text 988.` — provided as a fixed template; **never sent as an automatic clinical reply** in this demo.
  Red-flag messages never receive an automatic reply.
- **Implementation:** `backend/app/rules/consent.py` (`evaluate_consent`, `emergency_notice`), `backend/app/triage.py`.
- **Sample values:** `consent.require_consent_for_notification: true`, `consent.portal_notification`, `consent.emergency_notice` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_notes_triage_consent.py::test_consent_*`, `test_opt_out_*`, `test_fixed_texts_*`, `test_portal_notification_gate_*`.

### E1 — Evidence-first intake review

- **Plain English:** For every allergy, medication, referral and condition, the extractor stores the extracted value together with the exact `source_quote` line from the intake text. Every supported value's quote must be an exact substring of the source (`quote_verified: true`). The whole intake becomes `REVIEW` when any value is:
  - `MISSING` — section absent, or referral has no expiry;
  - `CONFLICTING` — multiple differing lines for the same field (e.g., "No known allergies" and "Peanuts");
  - `EXPIRED` — referral expiry earlier than the demo date;
  - `UNSUPPORTED` — a claimed value with no supporting text in the source;
  - referral `EXPIRING_SOON` within 14 days warns without forcing review.
  No value is ever invented without evidence.
- **Implementation:** `backend/app/intake.py::extract_intake`, `frontend/src/pages/IntakesPage.jsx`.
- **Sample values:** `intake.required_fields: [allergy, medication, referral, condition]`, `intake.referral_expiry_alert_days: 14` — **UNAPPROVED: dietitian or attorney to confirm.**
- **Tests:** `backend/tests/test_intake.py::test_*`.

## Audit chain

- **Plain English:** Each tenant has an independent SHA-256 hash chain. Every entry stores `prev_hash` and `entry_hash`; `entry_hash = SHA-256(prev_hash + "|" + canonical_json(payload))` with payload = tenant, seq, timestamp, actor, role, action, entity, detail. Seeded records are `Persisted seeded audit log`; browser-session entries are `Sandbox session: resets on reload` and continue from the persisted head, so the chain stays intact across both.
- **Events include:** `record.viewed`, `break_glass.requested`, `break_glass.owner_notified`, `break_glass.revoked`, `rule_pack.proposed`, `rule_pack.signed_off`, `rule_pack.activated`, `rule_pack.activation_denied`, `vendor_gate.checked`, `data_use_gate.checked`, `tenant.exported`, `offboarding.access_revoked`, `offboarding.retention_note_acknowledged`, `message.triaged`, `intake.reviewed`.
- **Implementation:** `backend/app/audit.py`, `frontend/src/pages/AuditPage.jsx`.
- **Tests:** `backend/tests/test_audit.py`.

## Medical / legal boundaries

- The software never gives nutrition advice and never replies with clinical content.
- Automated patient-facing text is limited to the fixed notification and fixed emergency notice template above.
- All data is synthetic. No real people, patients, providers or payers.
- The demo banner is: `SYNTHETIC DEMO - NOT MEDICAL ADVICE - NOT LEGAL ADVICE - NOT A HIPAA-COMPLIANT PRODUCT - NO REAL PATIENT DATA`.
- The footer is: `Demo, not legal or compliance advice.`
