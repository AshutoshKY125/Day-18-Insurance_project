import { useState } from 'react';
import { Link } from 'react-router-dom';

import { analysePolicy, downloadOriginal } from '../api/analyzer.js';
import { Alert } from '../components/Alert.jsx';
import { AnalysisReport } from '../components/AnalysisReport.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { DownloadButton } from '../components/DownloadButton.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useAuth } from '../context/useAuth.js';
import { checkPdf } from '../utils/pdf.js';
import styles from './PolicyDecoderPage.module.css';

export function PolicyDecoderPage() {
  const { status } = useAuth();
  const [file, setFile] = useState(null);
  const [policyType, setPolicyType] = useState('auto');
  const [keepOriginal, setKeepOriginal] = useState(false);
  const [fileError, setFileError] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function choose(chosen) {
    setReport(null);
    setError(null);
    const problem = await checkPdf(chosen);
    setFileError(problem);
    setFile(problem ? null : chosen);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!file) {
      setFileError('Please choose a PDF file.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const loggedIn = status === 'authenticated';
      setReport(await analysePolicy(file, policyType, { keepOriginal: loggedIn && keepOriginal }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Policy decoder"
        lead="Upload a health or motor policy wording PDF. We highlight the waiting periods, co-pays, caps, exclusions and deadlines that are easy to miss."
        actions={
          status === 'authenticated' && (
            <Button to="/policy-decoder/history" variant="secondary">
              My saved reports
            </Button>
          )
        }
      />

      <Card>
        <form onSubmit={handleSubmit} className={styles.form}>
          {/* The real <input type="file"> stays in the page (keyboard and screen-reader
              friendly); the drop zone around it only adds drag-and-drop for mouse users. */}
          <div
            className={`${styles.dropZone} ${dragging ? styles.dragging : ''}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              const dropped = e.dataTransfer.files?.[0];
              if (dropped) choose(dropped);
            }}
          >
            <Field
              label="Policy PDF"
              hint="Text-based PDF, up to 10 MB. Drag it here or choose a file."
              error={fileError}
            >
              {(props) => (
                <input
                  {...props}
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(e) => choose(e.target.files?.[0] ?? null)}
                />
              )}
            </Field>
            {file && (
              <p className={styles.chosen}>
                Ready: <strong>{file.name}</strong> ({Math.ceil(file.size / 1024)} KB)
              </p>
            )}
          </div>

          <fieldset className={styles.types}>
            <legend>Policy type</legend>
            {[
              ['auto', 'Detect automatically'],
              ['health', 'Health'],
              ['motor', 'Motor (car / bike)'],
            ].map(([value, label]) => (
              <label key={value} className={styles.radio}>
                <input
                  type="radio"
                  name="policy_type"
                  value={value}
                  checked={policyType === value}
                  onChange={() => setPolicyType(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>

          {status === 'authenticated' && (
            <label className={styles.radio}>
              <input
                type="checkbox"
                checked={keepOriginal}
                onChange={(e) => setKeepOriginal(e.target.checked)}
              />
              Also keep a copy of the PDF, so I can download it again (deleted with the report)
            </label>
          )}

          <Button type="submit" busy={busy}>
            {busy ? 'Reading your policy…' : 'Decode policy'}
          </Button>
        </form>

        {status !== 'authenticated' && (
          <p className={styles.note}>
            Your PDF is analysed and then discarded. <Link to="/login">Log in</Link> to also keep
            the report in your history.
          </p>
        )}
        <p className={styles.note}>
          No policy to hand? The repository&apos;s <code>data/sample-policies</code> folder has 10
          fictional ones.
        </p>
      </Card>

      <div aria-live="polite" className={styles.results}>
        {error && <ErrorMessage error={error} title="Could not analyse this PDF" />}
        {report && (
          <>
            {report.saved && (
              <Alert tone="success">
                Saved to <Link to="/policy-decoder/history">your reports</Link>
                {report.original_kept && ', with a copy of the PDF'}.
              </Alert>
            )}
            {report.saved && keepOriginal && !report.original_kept && (
              <Alert tone="warning">
                The report is saved, but a copy of the PDF could not be kept right now.
              </Alert>
            )}
            {report.original_kept && (
              <p>
                <DownloadButton download={() => downloadOriginal(report.id)} size="sm">
                  Download the PDF
                </DownloadButton>
              </p>
            )}
            <AnalysisReport report={report} />
          </>
        )}
      </div>
    </>
  );
}
