import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import {
  decideClaim,
  downloadAdminClaimDocument,
  getAdminClaim,
  reassessClaim,
  revealClaimContact,
} from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Alert } from '../components/Alert.jsx';
import { AssessmentPoints } from '../components/AssessmentPoints.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ConfidenceMeter } from '../components/ConfidenceMeter.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { MoneyInput } from '../components/MoneyInput.jsx';
import { OrderTimeline } from '../components/OrderTimeline.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { RevealPersonalData } from '../components/RevealPersonalData.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate, formatDateTime } from '../utils/dates.js';
import { formatInr, paiseToRupeesInput, rupeesToPaise } from '../utils/money.js';
import { CLAIM_STATUS_LABELS, claimTone } from '../utils/status.js';
import styles from './AdminClaimPage.module.css';

const POLL_MS = 4000;
const MIN_NOTE = 10;
const CHECK_TONES = { pass: 'success', warn: 'warning', fail: 'danger' };
const CHECK_WORDS = { pass: '✓ Pass', warn: '! Check', fail: '✗ Fail' };

const CHECK_COLUMNS = [
  {
    key: 'status',
    label: 'Result',
    render: (c) => <Badge tone={CHECK_TONES[c.status]}>{CHECK_WORDS[c.status]}</Badge>,
  },
  { key: 'label', label: 'Check' },
  { key: 'detail', label: 'Detail' },
];

const humanise = (key) => key.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase());

/**
 * The validator dashboard: everything the claims officer needs on one page. The AI's
 * recommendation, confidence, reasons, doubts and risks with verified evidence, the system
 * checks, the documents, and the APPROVE / REJECT decision.
 */
export function AdminClaimPage() {
  const { claimId } = useParams();
  const claim = useApi((signal) => getAdminClaim(claimId, { signal }), [claimId]);
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  const [noteError, setNoteError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);
  const { reload } = claim;
  const c = claim.data;

  // Pre-fill the amount with the AI's suggested payout (or the claimed amount) once loaded.
  const suggested = c?.assessment?.suggested_payout_paise ?? c?.claimed_amount_paise;
  useEffect(() => {
    if (suggested) setAmount(paiseToRupeesInput(suggested));
  }, [suggested]);

  // While the assessment runs, refresh until it is ready.
  useEffect(() => {
    if (c?.status !== 'submitted') return undefined;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [c?.status, reload]);

  if (claim.loading && !c) return <Loading label="Loading claim…" />;
  if (claim.error) {
    return (
      <>
        <PageHeader title="Claim" />
        <ErrorMessage error={claim.error} onRetry={claim.error.status === 404 ? null : reload} />
      </>
    );
  }

  const a = c.assessment;
  const openDocument = (docId) => downloadAdminClaimDocument(c.id, docId);

  async function decide(decision) {
    if (note.trim().length < MIN_NOTE) {
      setNoteError(`Write at least ${MIN_NOTE} characters: the customer will read this.`);
      return;
    }
    setNoteError(null);
    const body = { decision, note: note.trim() };
    if (decision === 'approve') {
      const paise = rupeesToPaise(amount);
      if (!paise) {
        setActionError({ message: 'Enter the amount to pay, in rupees.' });
        return;
      }
      body.approved_amount_paise = paise;
    }
    setBusy(decision);
    setActionError(null);
    try {
      claim.setData(await decideClaim(c.id, body));
    } catch (err) {
      setActionError(err);
    } finally {
      setBusy(null);
    }
  }

  async function rerun() {
    setBusy('reassess');
    setActionError(null);
    try {
      claim.setData(await reassessClaim(c.id));
    } catch (err) {
      setActionError(err);
    } finally {
      setBusy(null);
    }
  }

  const approveAi = a?.recommendation === 'approve';

  return (
    <>
      <p className={styles.back}>
        <Link to="/admin/claims">← All claims</Link>
      </p>
      <PageHeader
        title={`${c.claim_ref} · ${c.claim_type_label}`}
        tabTitle={`Claim ${c.claim_ref}`}
        lead={`${c.claimant_name ?? `User #${c.user_id}`} · policy ${c.policy_number} · claimed ${c.claimed_display}`}
      />
      <AdminNav />

      <div className={styles.layout}>
        <div className={styles.main}>
          <Card as="section" aria-labelledby="ai-title" className={styles.verdictCard}>
            <h2 id="ai-title" className={styles.h2}>
              AI recommendation
            </h2>
            {c.status === 'submitted' && <Loading label="The AI is reading the documents…" />}
            {a && (
              <>
                <div className={styles.verdict}>
                  <span
                    className={`${styles.verdictBadge} ${approveAi ? styles.approve : styles.reject}`}
                  >
                    {approveAi ? '✓ APPROVE' : '✗ REJECT'}
                  </span>
                  <div className={styles.meterBox}>
                    <ConfidenceMeter value={a.confidence} />
                  </div>
                </div>
                <p className={styles.summary}>{a.summary}</p>
                <ul className={styles.meta}>
                  <li>
                    {a.mode === 'ai' ? `AI assessment (${a.model})` : 'Rules only (AI not used)'}
                  </li>
                  {a.mode === 'ai' && (
                    <li>
                      {a.citations_verified} of {a.citations_total} quotes found in their sources
                    </li>
                  )}
                  {a.suggested_payout_paise != null && (
                    <li>Suggested payout {formatInr(a.suggested_payout_paise)}</li>
                  )}
                  <li>Assessed {formatDateTime(a.generated_at)}</li>
                </ul>
                {a.notes.length > 0 && (
                  <Alert tone="warning" title="Adjusted by the system checks">
                    <ul className={styles.notes}>
                      {a.notes.map((n) => (
                        <li key={n}>{n}</li>
                      ))}
                    </ul>
                  </Alert>
                )}
              </>
            )}
            {c.ai_status === 'failed' && (
              <Alert tone="danger" title="The AI assessment failed">
                <p>{c.ai_error}</p>
              </Alert>
            )}
            {c.can_reassess && (
              <Button variant="ghost" size="sm" busy={busy === 'reassess'} onClick={rerun}>
                Run the AI assessment again
              </Button>
            )}
          </Card>

          {a && (
            <Card as="section" aria-labelledby="why-title">
              <h2 id="why-title" className="visually-hidden">
                Reasons, doubts and risks
              </h2>
              <AssessmentPoints
                id="reasons-title"
                title={`Why ${approveAi ? 'approve' : 'reject'}`}
                points={a.reasons}
                empty="No reasons given."
                openDocument={openDocument}
              />
              <AssessmentPoints
                id="doubts-title"
                title="Points of doubt"
                points={a.doubts}
                empty="Nothing unclear was found."
                openDocument={openDocument}
              />
              <AssessmentPoints
                id="risks-title"
                title="Risks"
                points={a.risks}
                empty="No fraud or financial risk indicators were found."
                openDocument={openDocument}
              />
              {a.missing_information.length > 0 && (
                <section aria-labelledby="missing-title" className={styles.missing}>
                  <h3 id="missing-title" className={styles.h3}>
                    Would make the decision safer
                  </h3>
                  <ul>
                    {a.missing_information.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                </section>
              )}
            </Card>
          )}

          <Card as="section" aria-labelledby="checks-title">
            <h2 id="checks-title" className={styles.h2}>
              System checks
            </h2>
            <DataTable
              caption="System checks"
              columns={CHECK_COLUMNS}
              rows={c.rule_checks}
              rowKey={(r) => r.id}
            />
          </Card>

          <Card as="section" aria-labelledby="form-title">
            <h2 id="form-title" className={styles.h2}>
              What the customer told us
            </h2>
            <p className={styles.story}>{c.description}</p>
            <dl className={styles.facts}>
              <dt>Incident date</dt>
              <dd>{formatDate(c.incident_date)}</dd>
              <dt>Amount claimed</dt>
              <dd>{c.claimed_display}</dd>
              {Object.entries(c.details).map(([key, value]) => (
                <div key={key} className={styles.factRow}>
                  <dt>{humanise(key)}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Card>

          <Card as="section" aria-labelledby="docs-title">
            <h2 id="docs-title" className={styles.h2}>
              Documents ({c.documents.length})
            </h2>
            <ul className={styles.docs}>
              {c.documents.map((d, i) => (
                <li key={d.id} className={styles.doc}>
                  <div>
                    <strong>
                      D{i + 1} · {d.doc_type_label}
                    </strong>
                    <p className={styles.muted}>
                      {d.file_name} · {d.page_count} page(s)
                    </p>
                  </div>
                  <DownloadButton size="sm" download={() => openDocument(d.id)}>
                    Open
                  </DownloadButton>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <aside className={styles.side}>
          <Card as="section" aria-labelledby="decision-title" className={styles.decision}>
            <h2 id="decision-title" className={styles.h2}>
              Your decision
            </h2>
            <p>
              Status: <Badge tone={claimTone(c.status)}>{c.status_label}</Badge>
            </p>
            {c.can_decide && (
              <>
                <Field
                  label="Amount to pay (if approving)"
                  hint={`Claimed ${c.claimed_display}${
                    a?.suggested_payout_paise != null
                      ? `; AI suggests ${formatInr(a.suggested_payout_paise)}`
                      : ''
                  }.`}
                >
                  {(props) => <MoneyInput {...props} value={amount} onChange={setAmount} />}
                </Field>
                <Field
                  label="Note to the customer"
                  hint="The reason for your decision. It is e-mailed to the customer."
                  error={noteError}
                  required
                >
                  {(props) => (
                    <textarea
                      {...props}
                      rows={4}
                      maxLength={2000}
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                    />
                  )}
                </Field>
                <div className={styles.buttons}>
                  <ConfirmButton
                    variant="primary"
                    question={`Approve and pay ${amount ? `₹${amount}` : 'this claim'}? This is final.`}
                    confirmLabel="Yes, approve"
                    cancelLabel="Back"
                    busy={busy === 'approve'}
                    onConfirm={() => decide('approve')}
                  >
                    APPROVE
                  </ConfirmButton>
                  <ConfirmButton
                    question="Reject this claim? This is final."
                    confirmLabel="Yes, reject"
                    cancelLabel="Back"
                    busy={busy === 'reject'}
                    onConfirm={() => decide('reject')}
                  >
                    REJECT
                  </ConfirmButton>
                </div>
              </>
            )}
            {c.decided_at && (
              <dl className={styles.facts}>
                <dt>Decided</dt>
                <dd>{formatDateTime(c.decided_at)}</dd>
                {c.approved_amount_paise != null && (
                  <>
                    <dt>Approved amount</dt>
                    <dd>{formatInr(c.approved_amount_paise)}</dd>
                  </>
                )}
                <dt>Note</dt>
                <dd>{c.decision_note}</dd>
              </dl>
            )}
            <div aria-live="polite">
              <ErrorMessage error={actionError} title="Could not save the decision" />
            </div>
          </Card>

          <Card as="section" aria-labelledby="policy-title">
            <h2 id="policy-title" className={styles.h2}>
              Policy
            </h2>
            <dl className={styles.facts}>
              <dt>Product</dt>
              <dd>
                {c.policy.product_name} ({c.policy.plan_type.replaceAll('_', ' ')})
              </dd>
              <dt>Insurer</dt>
              <dd>{c.policy.insurer_name}</dd>
              <dt>Claimant e-mail</dt>
              <dd>
                <RevealPersonalData
                  masked={c.claimant_email ?? '—'}
                  reveal={(reason) => revealClaimContact(c.id, reason)}
                  render={(d) => <strong>{d.claimant_email}</strong>}
                />
              </dd>
              <dt>Policyholder</dt>
              <dd>{c.policy.proposer_name}</dd>
              <dt>Cover</dt>
              <dd>
                {formatDate(c.policy.cover_start)} to {formatDate(c.policy.cover_end)}
              </dd>
              {c.policy.sum_insured_paise != null && (
                <>
                  <dt>{c.category === 'health' ? 'Sum insured' : 'IDV'}</dt>
                  <dd>{formatInr(c.policy.sum_insured_paise)}</dd>
                </>
              )}
              {c.policy.vehicle_registration_number && (
                <>
                  <dt>Vehicle</dt>
                  <dd>{c.policy.vehicle_registration_number}</dd>
                </>
              )}
            </dl>
          </Card>

          <Card as="section" aria-labelledby="history-title">
            <h2 id="history-title" className={styles.h2}>
              History
            </h2>
            <OrderTimeline history={c.history} labels={CLAIM_STATUS_LABELS} />
          </Card>
        </aside>
      </div>
    </>
  );
}
