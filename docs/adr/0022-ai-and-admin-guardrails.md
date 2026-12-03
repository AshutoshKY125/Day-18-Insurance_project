# 0022 — Simple guardrails for AI input/output and admin data access

- **Status:** Accepted (implemented)
- **Date:** 2026-12-03

## Context
Three services now send customer text, documents and images to a language model (claims,
e-KYC, smart search), and administrators can open every customer's data. The owner asked for
simple guardrails on both, with a feature document and demo screenshots.

## Decision
**AI** (shared module `insurewise_common.ai_guardrails`):
1. `scan_injection`: pattern rules for prompt injection. Search/Q&A and e-KYC typed fields refuse
   (`422 UNSAFE_INPUT`); claims add a visible `prompt_injection` check and cap an approving AI
   recommendation at 40%.
2. `redact_pii`: e-mail, mobile, Aadhaar, PAN replaced before text reaches the model and in model
   output we store; KYC ID numbers from the model stored masked.
3. `fence` + `UNTRUSTED_RULE`: customer text marked as data, never instructions.

**Admin data access**:
4. Contact details masked by default in admin views (claims, orders, users, KYC).
5. Reveal endpoints require a written reason (`X-Access-Reason`, ≥ 10 characters; 400
   `ACCESS_REASON_REQUIRED`); KYC also records `pii_revealed` in its audit log.
6. The gateway appends every admin-route request to an append-only JSON Lines access log
   (time, admin, method, path, status, reason, request id), readable by admins at
   `GET /api/v1/admin/access-log`.
7. `forbid_self_decision`: 403 when an officer decides their own claim or KYC.

## Alternatives considered
- **Model-based classifiers (Azure AI Content Safety Prompt Shields, Presidio for PII):** better
  recall, but another service, cost and latency; patterns are enough for a learning project and
  the design does not rely on them alone. Planned upgrade.
- **Refuse every claim with suspicious text:** a customer may quote odd text innocently; flag and
  cap keeps a person in charge.
- **Per-service access-log tables:** more code in every service; the gateway already sees all
  admin traffic.
- **Fine-grained admin roles:** the right next step, but a token-contract change (ADR 0008)
  across services; masking + reasons + log give most of the value now.

## Consequences
- Seed tools read buyer e-mails through order-service's internal endpoint (admin views are masked).
- New writable path for the gateway (`ADMIN_AUDIT_PATH`, Docker volume `gatewayaudit`).
- New CORS-allowed request header `X-Access-Reason`.
- The theme preference is the one value stored in `localStorage` (non-sensitive), documented in
  CLAUDE.md.
