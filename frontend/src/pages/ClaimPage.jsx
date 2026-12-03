import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import {
  deleteClaim,
  downloadClaimDocument,
  getClaim,
  getClaimRequirements,
  removeClaimDocument,
  submitClaim,
  uploadClaimDocument,
} from '../api/claims.js';
import { Alert } from '../components/Alert.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { OrderTimeline } from '../components/OrderTimeline.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate } from '../utils/dates.js';
import { formatInr } from '../utils/money.js';
import { checkPdf } from '../utils/pdf.js';
import { CLAIM_STATUS_LABELS, claimTone } from '../utils/status.js';
import styles from './ClaimPage.module.css';

const POLL_MS = 4000;

/** A claim: attach documents and submit while it is a draft; follow it afterwards. */
export function ClaimPage() {
  const { claimId } = useParams();
  const navigate = useNavigate();
  const claim = useApi((signal) => getClaim(claimId, { signal }), [claimId]);
  const requirements = useApi((signal) => getClaimRequirements({ signal }), []);
  const [docType, setDocType] = useState('');
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState(null);
  const [declared, setDeclared] = useState(false);
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);
  const fileInput = useRef(null);

  const c = claim.data;
  const { reload } = claim;
  // While the automatic checks run, refresh now and then so the status moves on by itself.
  useEffect(() => {
    if (c?.status !== 'submitted') return undefined;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [c?.status, reload]);

  if (claim.loading && !c) return <Loading label="Loading claim…" />;
  if (claim.error)
    return (
      <ErrorMessage
        error={claim.error}
        onRetry={claim.error.status === 404 ? null : claim.reload}
      />
    );

  const spec = requirements.data?.claim_types.find((t) => t.type === c.claim_type);
  const docTypes = spec ? [...spec.required_documents, ...spec.optional_documents] : [];
  const attached = new Set(c.documents.map((d) => d.doc_type));

  async function run(name, action) {
    setBusy(name);
    setActionError(null);
    try {
      await action();
    } catch (err) {
      setActionError(err);
    } finally {
      setBusy(null);
    }
  }

  async function chooseFile(chosen) {
    const problem = await checkPdf(chosen);
    setFileError(problem);
    setFile(problem ? null : chosen);
  }

  const upload = (event) => {
    event.preventDefault();
    if (!docType || !file) {
      setFileError(!file ? 'Choose a PDF file.' : null);
      return;
    }
    run('upload', async () => {
      await uploadClaimDocument(c.id, docType, file);
      setFile(null);
      setDocType('');
      if (fileInput.current) fileInput.current.value = '';
      claim.reload();
    });
  };

  return (
    <>
      <p className={styles.back}>
        <Link to="/claims">← My claims</Link>
      </p>
      <PageHeader
        title={c.claim_type_label}
        tabTitle={`Claim ${c.claim_ref}`}
        lead={`${c.claim_ref} · ${c.product_name} · policy ${c.policy_number}`}
      />

      <div className={styles.layout}>
        <div className={styles.main}>
          <Card as="section" aria-labelledby="status-title">
            <h2 id="status-title" className={styles.h2}>
              Status: <Badge tone={claimTone(c.status)}>{c.status_label}</Badge>
            </h2>
            {c.status === 'draft' && (
              <p>Attach every required document, confirm the declaration, then submit.</p>
            )}
            {c.status === 'submitted' && (
              <Loading label="Submitted. Our automatic checks are reading your documents…" />
            )}
            {c.status === 'awaiting_review' && (
              <p>A claims officer is reviewing your claim. We will e-mail you the decision.</p>
            )}
            {c.status === 'approved' && (
              <Alert tone="success" title="Claim approved">
                <p>
                  Approved amount: <strong>{formatInr(c.approved_amount_paise)}</strong> (you
                  claimed {c.claimed_display}).
                </p>
                {c.decision_note && <p>Note: {c.decision_note}</p>}
              </Alert>
            )}
            {c.status === 'rejected' && (
              <Alert tone="danger" title="Claim not approved">
                <p>Reason: {c.decision_note}</p>
                <p>
                  If you disagree, contact the insurer&apos;s grievance cell or the Insurance
                  Ombudsman.
                </p>
              </Alert>
            )}
          </Card>

          <Card as="section" aria-labelledby="docs-title">
            <h2 id="docs-title" className={styles.h2}>
              Documents
            </h2>
            {spec && (
              <ul className={styles.checklist} aria-label="Required documents">
                {spec.required_documents.map((d) => (
                  <li key={d.key} className={attached.has(d.key) ? styles.done : styles.todo}>
                    <span aria-hidden="true">{attached.has(d.key) ? '✓' : '○'}</span> {d.label}
                    <span className="visually-hidden">
                      {attached.has(d.key) ? ' (attached)' : ' (still needed)'}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {c.documents.length > 0 && (
              <ul className={styles.docs}>
                {c.documents.map((d) => (
                  <li key={d.id} className={styles.doc}>
                    <div>
                      <strong>{d.doc_type_label}</strong>
                      <p className={styles.muted}>
                        {d.file_name} · {d.page_count} page(s) · {Math.ceil(d.size_bytes / 1024)} KB
                      </p>
                    </div>
                    <div className={styles.docActions}>
                      <DownloadButton size="sm" download={() => downloadClaimDocument(c.id, d.id)}>
                        Open
                      </DownloadButton>
                      {c.can_edit && (
                        <Button
                          size="sm"
                          variant="ghost"
                          busy={busy === d.id}
                          aria-label={`Remove ${d.doc_type_label}`}
                          onClick={() =>
                            run(d.id, async () => {
                              await removeClaimDocument(c.id, d.id);
                              claim.reload();
                            })
                          }
                        >
                          Remove
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {c.can_edit && (
              <form onSubmit={upload} className={styles.upload} noValidate>
                <Field label="Document type" required>
                  {(props) => (
                    <select
                      {...props}
                      value={docType}
                      onChange={(event) => setDocType(event.target.value)}
                    >
                      <option value="">Choose…</option>
                      {docTypes.map((d) => (
                        <option key={d.key} value={d.key}>
                          {d.label}
                          {spec.required_documents.includes(d) ? ' (required)' : ''}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
                <Field label="PDF file" hint="Text PDF, up to 10 MB." error={fileError} required>
                  {(props) => (
                    <input
                      {...props}
                      ref={fileInput}
                      type="file"
                      accept="application/pdf,.pdf"
                      onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
                    />
                  )}
                </Field>
                <Button type="submit" variant="secondary" busy={busy === 'upload'}>
                  Attach document
                </Button>
              </form>
            )}
          </Card>

          <div aria-live="polite">
            <ErrorMessage error={actionError} title="That did not work" />
          </div>

          {c.can_edit && (
            <Card as="section" aria-labelledby="submit-title">
              <h2 id="submit-title" className={styles.h2}>
                Submit
              </h2>
              <label className={styles.declaration}>
                <input
                  type="checkbox"
                  checked={declared}
                  onChange={(event) => setDeclared(event.target.checked)}
                />
                I declare that the information and documents I gave are true and complete. I
                understand that a false claim can be rejected and the policy cancelled.
              </label>
              {!c.can_submit && (
                <p className={styles.muted}>
                  Still needed: {c.missing_documents.map((d) => d.label).join(', ')}.
                </p>
              )}
              <div className={styles.submitRow}>
                <Button
                  busy={busy === 'submit'}
                  disabled={!c.can_submit || !declared}
                  onClick={() =>
                    run('submit', async () => {
                      claim.setData(await submitClaim(c.id));
                    })
                  }
                >
                  Submit claim
                </Button>
                <ConfirmButton
                  variant="ghost"
                  question="Delete this draft and its documents?"
                  confirmLabel="Yes, delete"
                  busy={busy === 'delete'}
                  onConfirm={() =>
                    run('delete', async () => {
                      await deleteClaim(c.id);
                      navigate('/claims');
                    })
                  }
                >
                  Delete draft
                </ConfirmButton>
              </div>
            </Card>
          )}
        </div>

        <aside className={styles.side}>
          <Card as="section" aria-labelledby="summary-title">
            <h2 id="summary-title" className={styles.h2}>
              Summary
            </h2>
            <dl className={styles.facts}>
              <dt>Date of incident</dt>
              <dd>{formatDate(c.incident_date)}</dd>
              <dt>Amount claimed</dt>
              <dd>{c.claimed_display}</dd>
              <dt>Insurer</dt>
              <dd>{c.insurer_name}</dd>
            </dl>
            <h3 className={styles.h3}>What happened</h3>
            <p className={styles.story}>{c.description}</p>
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
