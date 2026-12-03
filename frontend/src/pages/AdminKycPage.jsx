import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';

import {
  getKycApplication,
  getKycImage,
  revealKycContact,
  reverifyKyc,
  reviewKyc,
} from '../api/admin.js';
import { AdminNav } from '../components/AdminNav.jsx';
import { Alert } from '../components/Alert.jsx';
import { AuthImage } from '../components/AuthImage.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { DataTable } from '../components/DataTable.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { RevealPersonalData } from '../components/RevealPersonalData.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate, formatDateTime } from '../utils/dates.js';
import { kycTone } from '../utils/status.js';
import styles from './AdminKycPage.module.css';

const POLL_MS = 3000;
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
const AUDIT_COLUMNS = [
  { key: 'at', label: 'When', render: (e) => formatDateTime(e.at) },
  { key: 'actor', label: 'Who' },
  { key: 'action', label: 'What' },
  { key: 'detail', label: 'Detail' },
];

/** One KYC application for the reviewer: images side by side, checks, model output, audit. */
export function AdminKycPage() {
  const { kycId } = useParams();
  const app = useApi((signal) => getKycApplication(kycId, { signal }), [kycId]);
  const [note, setNote] = useState('');
  const [noteError, setNoteError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);
  const { reload } = app;
  const a = app.data;

  useEffect(() => {
    if (a?.status !== 'submitted') return undefined;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [a?.status, reload]);

  if (app.loading && !a) return <Loading label="Loading application…" />;
  if (app.error) return <ErrorMessage error={app.error} onRetry={reload} />;

  const doc = a.ai?.document ?? {};
  const kinds = a.files.map((f) => f.kind);

  async function run(name, action) {
    setBusy(name);
    setActionError(null);
    try {
      app.setData(await action());
    } catch (err) {
      setActionError(err);
    } finally {
      setBusy(null);
    }
  }

  function decide(decision) {
    if (note.trim().length < MIN_NOTE) {
      setNoteError(`Write at least ${MIN_NOTE} characters for the audit log.`);
      return;
    }
    setNoteError(null);
    run(decision, () => reviewKyc(a.id, { decision, note: note.trim() }));
  }

  const compare = [
    ['Name', a.full_name, doc.full_name],
    ['Date of birth', formatDate(a.date_of_birth), doc.date_of_birth],
    ['Gender', a.gender, doc.gender],
    ['ID number', a.id_number_masked, doc.id_number],
    ['Address', a.address, doc.address],
    ['Expiry', '—', doc.expiry_date],
  ];

  return (
    <>
      <p className={styles.back}>
        <Link to="/admin/kyc">← All applications</Link>
      </p>
      <PageHeader
        title={`${a.ref} · ${a.full_name}`}
        tabTitle={`KYC ${a.ref}`}
        lead={`${a.id_type_label} · user #${a.user_id} · submitted ${formatDateTime(a.submitted_at)}`}
      />
      <AdminNav />

      <div className={styles.layout}>
        <div className={styles.main}>
          <Card as="section" aria-labelledby="images-title">
            <h2 id="images-title" className={styles.h2}>
              ID photo and live selfie
            </h2>
            <div className={styles.images}>
              {kinds.includes('id_front') && (
                <figure className={styles.figure}>
                  <AuthImage load={() => getKycImage(a.id, 'id_front')} alt="ID document, front" />
                  <figcaption>ID front</figcaption>
                </figure>
              )}
              {kinds.includes('id_back') && (
                <figure className={styles.figure}>
                  <AuthImage load={() => getKycImage(a.id, 'id_back')} alt="ID document, back" />
                  <figcaption>ID back</figcaption>
                </figure>
              )}
              {kinds.includes('selfie') && (
                <figure className={styles.figure}>
                  <AuthImage load={() => getKycImage(a.id, 'selfie')} alt="Live selfie" />
                  <figcaption>Selfie</figcaption>
                </figure>
              )}
            </div>
            {a.ai && (
              <ul className={styles.facts}>
                <li>
                  <strong>Face:</strong> {a.ai.face.comparison} ({a.ai.face.similarity}/100).{' '}
                  {a.ai.face.notes}
                </li>
                <li>
                  <strong>Gesture seen:</strong> {a.ai.liveness.gesture_seen.replaceAll('_', ' ')} ·{' '}
                  <strong>one real person:</strong> {a.ai.liveness.single_real_person}.{' '}
                  {a.ai.liveness.notes}
                </li>
                <li>
                  <strong>Document:</strong> {doc.detected_type} · glare {doc.glare} · blur{' '}
                  {doc.blur}
                  {doc.tampering_suspected &&
                    ` · possible tampering: ${doc.tampering_signs.join('; ')}`}
                  {doc.is_screen_or_photocopy && ' · screen or photocopy'}
                </li>
                <li>
                  <strong>Summary:</strong> {a.ai.summary}
                </li>
              </ul>
            )}
            {a.status === 'submitted' && <Loading label="The model is checking the images…" />}
            {a.ai_status === 'failed' && (
              <Alert tone="danger" title="Verification failed">
                {a.ai_error}
              </Alert>
            )}
          </Card>

          <Card as="section" aria-labelledby="checks-title">
            <h2 id="checks-title" className={styles.h2}>
              Checks{' '}
              {a.risk_score != null && <span className={styles.risk}>risk {a.risk_score}/100</span>}
            </h2>
            <DataTable
              caption="Checks"
              columns={CHECK_COLUMNS}
              rows={a.checks}
              rowKey={(c) => c.id}
            />
          </Card>

          <Card as="section" aria-labelledby="compare-title">
            <h2 id="compare-title" className={styles.h2}>
              Entered vs read from the ID
            </h2>
            <DataTable
              caption="Entered versus read"
              columns={[
                { key: 0, label: 'Field', render: (r) => r[0] },
                { key: 1, label: 'Entered by the customer', render: (r) => r[1] },
                { key: 2, label: 'Read from the ID', render: (r) => r[2] ?? '—' },
              ]}
              rows={compare}
              rowKey={(r) => r[0]}
            />
          </Card>

          <Card as="section" aria-labelledby="audit-title">
            <h2 id="audit-title" className={styles.h2}>
              Audit log
            </h2>
            <DataTable
              caption="Audit log"
              columns={AUDIT_COLUMNS}
              rows={a.audit}
              rowKey={(e) => `${e.at}-${e.action}`}
            />
          </Card>
        </div>

        <aside className={styles.side}>
          <Card as="section" aria-labelledby="decision-title" className={styles.decision}>
            <h2 id="decision-title" className={styles.h2}>
              Decision
            </h2>
            <p>
              Status: <Badge tone={kycTone(a.status)}>{a.status_label}</Badge>
            </p>
            {a.decided_by && (
              <p className={styles.muted}>
                Decided by {a.decided_by === 'system' ? 'the system' : a.decided_by} on{' '}
                {formatDateTime(a.decided_at)}.{a.review_note && ` Note: ${a.review_note}`}
              </p>
            )}
            {a.reasons.length > 0 && (
              <Alert tone="danger" title="Told to the customer">
                <ul>
                  {a.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </Alert>
            )}
            {a.can_decide && (
              <>
                <Field label="Review note" hint="Kept in the audit log." error={noteError} required>
                  {(props) => (
                    <textarea
                      {...props}
                      rows={3}
                      maxLength={1000}
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                    />
                  )}
                </Field>
                <div className={styles.buttons}>
                  <ConfirmButton
                    variant="primary"
                    question="Mark this identity as verified? This is final."
                    confirmLabel="Yes, verify"
                    cancelLabel="Back"
                    busy={busy === 'verify'}
                    onConfirm={() => decide('verify')}
                  >
                    VERIFY
                  </ConfirmButton>
                  <ConfirmButton
                    question="Reject this application? The customer can start again."
                    confirmLabel="Yes, reject"
                    cancelLabel="Back"
                    busy={busy === 'reject'}
                    onConfirm={() => decide('reject')}
                  >
                    REJECT
                  </ConfirmButton>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  busy={busy === 'reverify'}
                  onClick={() => run('reverify', () => reverifyKyc(a.id))}
                >
                  Run the AI check again
                </Button>
              </>
            )}
            <ErrorMessage error={actionError} title="Could not save" />
          </Card>
          <Card as="section" aria-labelledby="person-title">
            <h2 id="person-title" className={styles.h2}>
              Applicant
            </h2>
            <dl className={styles.dl}>
              <dt>Contact</dt>
              <dd>
                <RevealPersonalData
                  masked={
                    <>
                      {a.mobile}
                      <br />
                      {a.address}
                    </>
                  }
                  reveal={(reason) => revealKycContact(a.id, reason)}
                  render={(d) => (
                    <>
                      <strong>{d.mobile}</strong>
                      <br />
                      {d.address}
                    </>
                  )}
                />
              </dd>
              <dt>Images sent as</dt>
              <dd>{a.image_mode === 'sas_url' ? '10-minute SAS links' : (a.image_mode ?? '—')}</dd>
            </dl>
          </Card>
        </aside>
      </div>
    </>
  );
}
