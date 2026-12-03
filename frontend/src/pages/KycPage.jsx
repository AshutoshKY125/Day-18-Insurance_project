import { useEffect, useState } from 'react';

import {
  deleteKyc,
  getKycRequirements,
  getMyKyc,
  newChallenge,
  startKyc,
  submitKyc,
  uploadIdDocument,
  uploadSelfie,
} from '../api/kyc.js';
import { Alert } from '../components/Alert.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ConfirmButton } from '../components/ConfirmButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { WebcamCapture } from '../components/WebcamCapture.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDate, formatDateTime, todayIst } from '../utils/dates.js';
import styles from './KycPage.module.css';

const POLL_MS = 3000;
const MAX_IMAGE_MB = 8;
const STEPS = ['Your details', 'ID document', 'Live selfie', 'Review and submit'];
const TONES = {
  verified: 'success',
  rejected: 'danger',
  manual_review: 'warning',
  submitted: 'info',
};
const EMPTY = {
  full_name: '',
  date_of_birth: '',
  gender: '',
  mobile: '',
  address_line: '',
  city: '',
  state: '',
  pincode: '',
  id_type: '',
  id_number: '',
};

/** Which wizard step a draft is on, from what it already has. */
function stepOf(app) {
  if (!app) return 0;
  const kinds = new Set(app.files.map((f) => f.kind));
  if (!kinds.has('id_front')) return 1;
  if (!kinds.has('selfie')) return 2;
  return 3;
}

function Stepper({ current }) {
  return (
    <ol className={styles.stepper} aria-label="Progress">
      {STEPS.map((label, i) => (
        <li
          key={label}
          className={i < current ? styles.done : i === current ? styles.current : ''}
          aria-current={i === current ? 'step' : undefined}
        >
          <span className={styles.stepNo} aria-hidden="true">
            {i < current ? '✓' : i + 1}
          </span>
          {label}
        </li>
      ))}
    </ol>
  );
}

function DetailsStep({ idTypes, onDone }) {
  const [form, setForm] = useState(EMPTY);
  const [consent, setConsent] = useState(false);
  const [errors, setErrors] = useState({});
  const [apiError, setApiError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));
  const example = idTypes.find((t) => t.value === form.id_type)?.example;

  async function submit(event) {
    event.preventDefault();
    const missing = Object.fromEntries(
      Object.entries(form)
        .filter(([, v]) => !v.trim())
        .map(([k]) => [k, 'Required.']),
    );
    if (!/^[6-9]\d{9}$/.test(form.mobile)) missing.mobile = 'A 10-digit Indian mobile number.';
    if (!/^[1-9]\d{5}$/.test(form.pincode)) missing.pincode = 'A 6-digit PIN code.';
    if (!consent) missing.consent = 'Please give your consent to continue.';
    setErrors(missing);
    if (Object.keys(missing).length) return;
    setBusy(true);
    setApiError(null);
    try {
      onDone(await startKyc({ ...form, consent: true }));
    } catch (err) {
      setApiError(err);
      if (typeof err.fieldErrors === 'function') setErrors(err.fieldErrors());
    } finally {
      setBusy(false);
    }
  }

  const text = (key, label, props = {}) => (
    <Field label={label} error={errors[key]} required>
      {(p) => <input {...p} {...props} value={form[key]} onChange={set(key)} />}
    </Field>
  );

  return (
    <form onSubmit={submit} noValidate className={styles.form}>
      <p className={styles.muted}>Enter everything exactly as printed on your ID.</p>
      <div className={styles.grid}>
        {text('full_name', 'Full name (as on the ID)', { autoComplete: 'name', maxLength: 120 })}
        {text('date_of_birth', 'Date of birth', { type: 'date', max: todayIst() })}
        <Field label="Gender" error={errors.gender} required>
          {(p) => (
            <select {...p} value={form.gender} onChange={set('gender')}>
              <option value="">Choose…</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="other">Other</option>
            </select>
          )}
        </Field>
        {text('mobile', 'Mobile number', {
          inputMode: 'numeric',
          maxLength: 10,
          autoComplete: 'tel-national',
        })}
        {text('address_line', 'Address', { autoComplete: 'street-address', maxLength: 200 })}
        {text('city', 'City', { maxLength: 60 })}
        {text('state', 'State', { maxLength: 60 })}
        {text('pincode', 'PIN code', {
          inputMode: 'numeric',
          maxLength: 6,
          autoComplete: 'postal-code',
        })}
        <Field label="ID document" error={errors.id_type} required>
          {(p) => (
            <select {...p} value={form.id_type} onChange={set('id_type')}>
              <option value="">Choose…</option>
              {idTypes.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field
          label="ID number"
          hint={
            example
              ? `For example ${example}. Aadhaar is stored masked (last 4 digits only).`
              : undefined
          }
          error={errors.id_number}
          required
        >
          {(p) => (
            <input
              {...p}
              value={form.id_number}
              maxLength={20}
              autoComplete="off"
              onChange={set('id_number')}
            />
          )}
        </Field>
      </div>
      <label className={styles.consent}>
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />I
        agree that my ID and a live photo are checked by an automated system and, if needed, by a
        person, only to verify my identity.
      </label>
      {errors.consent && <p className={styles.error}>{errors.consent}</p>}
      <ErrorMessage error={apiError} title="Could not start verification" />
      <Button type="submit" busy={busy}>
        Continue
      </Button>
    </form>
  );
}

function IdStep({ app, onDone }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  function choose(chosen) {
    setError(null);
    if (!chosen) return;
    if (!/^image\/(jpeg|png|webp)$/.test(chosen.type)) {
      setProblem('Please choose a JPEG, PNG or WebP photo of the ID.');
      return;
    }
    if (chosen.size > MAX_IMAGE_MB * 1024 * 1024) {
      setProblem(`The photo is larger than ${MAX_IMAGE_MB} MB.`);
      return;
    }
    setProblem(null);
    setFile(chosen);
    setPreview(URL.createObjectURL(chosen));
  }

  async function upload() {
    setBusy(true);
    setError(null);
    try {
      onDone(await uploadIdDocument(app.id, file, 'front'));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.form}>
      <p className={styles.muted}>
        Photograph the <strong>front</strong> of your {app.id_type_label} on a dark, flat surface:
        all four corners visible, no glare, no fingers over the text.
      </p>
      <Field
        label="Photo of the ID (front)"
        hint={`JPEG, PNG or WebP, up to ${MAX_IMAGE_MB} MB.`}
        error={problem}
        required
      >
        {(p) => (
          <input
            {...p}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            capture="environment"
            onChange={(e) => choose(e.target.files?.[0] ?? null)}
          />
        )}
      </Field>
      {preview && (
        <img src={preview} alt="Preview of the front of your ID" className={styles.preview} />
      )}
      <ErrorMessage error={error} title="Could not upload the ID" />
      <Button onClick={upload} busy={busy} disabled={!file}>
        Upload ID photo
      </Button>
    </div>
  );
}

function SelfieStep({ app, onDone }) {
  const [challenge, setChallenge] = useState(app.challenge);
  const [photo, setPhoto] = useState(null);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const expired = challenge && new Date(challenge.expires_at) < new Date();

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  async function getGesture() {
    setBusy(true);
    setError(null);
    try {
      const updated = await newChallenge(app.id);
      setChallenge(updated.challenge);
      setPhoto(null);
      setPreview(null);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function usePhoto() {
    setBusy(true);
    setError(null);
    try {
      onDone(await uploadSelfie(app.id, challenge.code, photo));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (!challenge || expired) {
    return (
      <div className={styles.form}>
        <p className={styles.muted}>
          We will ask you to make a random gesture in your selfie. It proves the photo is taken
          live, now, by you. You have 5 minutes once the gesture is shown.
        </p>
        {expired && <Alert tone="warning">The last gesture expired. Get a new one.</Alert>}
        <ErrorMessage error={error} />
        <Button onClick={getGesture} busy={busy}>
          Show my gesture and start the camera
        </Button>
      </div>
    );
  }
  return (
    <div className={styles.form}>
      <div className={styles.challenge} role="status">
        <span className={styles.challengeLabel}>Your gesture</span>
        <strong>{challenge.text}</strong>
        <span className={styles.muted}>
          Face the camera in good light, alone in the frame. Valid until{' '}
          {formatDateTime(challenge.expires_at)}.
        </span>
      </div>
      {photo ? (
        <>
          <img src={preview} alt="Your selfie (preview)" className={styles.preview} />
          <div className={styles.row}>
            <Button onClick={usePhoto} busy={busy}>
              Use this photo
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setPhoto(null);
                setPreview(null);
              }}
            >
              Retake
            </Button>
          </div>
        </>
      ) : (
        <WebcamCapture
          onCapture={(blob) => {
            setPhoto(blob);
            setPreview(URL.createObjectURL(blob));
          }}
        />
      )}
      <ErrorMessage error={error} title="Could not upload the selfie" />
    </div>
  );
}

function ReviewStep({ app, onSubmitted, onRestart }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const warnings = app.files.flatMap((f) => f.quality_warnings);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onSubmitted(await submitKyc(app.id));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.form}>
      <dl className={styles.facts}>
        <dt>Name</dt>
        <dd>{app.full_name}</dd>
        <dt>Date of birth</dt>
        <dd>{formatDate(app.date_of_birth)}</dd>
        <dt>ID</dt>
        <dd>
          {app.id_type_label} · {app.id_number_masked}
        </dd>
        <dt>Photos</dt>
        <dd>ID front ✓ · live selfie ✓</dd>
      </dl>
      {warnings.length > 0 && (
        <Alert tone="warning" title="Photo quality">
          {warnings.join('; ')}. You can still submit, but a retake may avoid a manual review.
        </Alert>
      )}
      <ErrorMessage error={error} />
      <div className={styles.row}>
        <Button onClick={submit} busy={busy}>
          Submit for verification
        </Button>
        <ConfirmButton
          variant="ghost"
          question="Start again? Your details and photos will be deleted."
          confirmLabel="Yes, start again"
          onConfirm={async () => {
            await deleteKyc(app.id);
            onRestart();
          }}
        >
          Start again
        </ConfirmButton>
      </div>
    </div>
  );
}

/** e-KYC: a four-step wizard, then the verification status. */
export function KycPage() {
  const requirements = useApi((signal) => getKycRequirements({ signal }), []);
  const mine = useApi(
    (signal) =>
      getMyKyc({ signal }).catch((err) => {
        if (err.status === 404) return null; // not started yet
        throw err;
      }),
    [],
  );
  const { reload, setData } = mine;
  const app = mine.data;

  useEffect(() => {
    if (app?.status !== 'submitted') return undefined;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [app?.status, reload]);

  if (requirements.loading || (mine.loading && !app)) return <Loading label="Loading…" />;
  const error = requirements.error || mine.error;
  if (error) return <ErrorMessage error={error} onRetry={reload} />;

  const draft = !app || app.status === 'draft';
  const step = stepOf(app);
  return (
    <>
      <PageHeader
        title="Verify your identity (e-KYC)"
        lead="Required by IRDAI before a policy is issued. It takes about 3 minutes: your details, a photo of your ID and a live selfie."
      />
      {draft ? (
        <>
          <Stepper current={step} />
          <Card as="section" aria-labelledby="step-title">
            <h2 id="step-title" className={styles.h2}>
              Step {step + 1} of 4: {STEPS[step]}
            </h2>
            {step === 0 && <DetailsStep idTypes={requirements.data.id_types} onDone={setData} />}
            {step === 1 && <IdStep app={app} onDone={setData} />}
            {step === 2 && <SelfieStep app={app} onDone={setData} />}
            {step === 3 && (
              <ReviewStep app={app} onSubmitted={setData} onRestart={() => setData(null)} />
            )}
          </Card>
        </>
      ) : (
        <Card as="section" aria-labelledby="status-title">
          <h2 id="status-title" className={styles.h2}>
            {app.ref}: <Badge tone={TONES[app.status] ?? 'neutral'}>{app.status_label}</Badge>
          </h2>
          {app.status === 'submitted' && <Loading label="Checking your ID and selfie…" />}
          {app.status === 'verified' && (
            <Alert tone="success" title="You're verified">
              Your identity was verified on {formatDateTime(app.decided_at)}.
            </Alert>
          )}
          {app.status === 'manual_review' && (
            <Alert tone="info" title="A person is checking">
              Some details need a human look. This usually takes one working day. Nothing more is
              needed from you now.
            </Alert>
          )}
          {app.status === 'rejected' && (
            <>
              <Alert tone="danger" title="We could not verify you">
                <ul>
                  {app.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </Alert>
              <Button onClick={() => setData(null)}>Start again</Button>
            </>
          )}
        </Card>
      )}
    </>
  );
}
