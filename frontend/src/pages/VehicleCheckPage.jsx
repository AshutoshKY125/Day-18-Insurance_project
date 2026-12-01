import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { insuranceStatus } from '../api/vehicles.js';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { VehicleResult } from '../components/VehicleResult.jsx';
import { looksLikeRegistration, normaliseRegistration } from '../utils/registration.js';
import styles from './VehicleCheckPage.module.css';

const EXAMPLES = ['MH12AB1234', 'KA05MJ2024', 'DL3CAB0001', 'TN09XY9999'];

export function VehicleCheckPage() {
  // The number lives in the URL (?number=...) so a result can be bookmarked or shared.
  const [params, setParams] = useSearchParams();
  const [input, setInput] = useState(params.get('number') ?? '');
  const [inputError, setInputError] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function check(raw) {
    const number = normaliseRegistration(raw);
    if (!looksLikeRegistration(number)) {
      setInputError('That does not look like a registration number. Example: MH12AB1234.');
      return;
    }
    setInputError(null);
    setError(null);
    setResult(null);
    setBusy(true);
    setParams({ number }, { replace: true });
    try {
      setResult(await insuranceStatus(number));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Check vehicle insurance"
        lead="Is a car or bike insured right now? Enter its registration number. No login needed."
      />
      <Card>
        <form
          className={styles.form}
          onSubmit={(event) => {
            event.preventDefault();
            check(input);
          }}
        >
          <Field
            label="Registration number"
            hint="As on the number plate. Spaces and dashes are fine."
            error={inputError}
            className={styles.field}
          >
            {(props) => (
              <input
                {...props}
                className={styles.input}
                value={input}
                onChange={(e) => setInput(e.target.value.toUpperCase())}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={16}
                placeholder="MH 12 AB 1234"
              />
            )}
          </Field>
          <Button type="submit" busy={busy}>
            Check status
          </Button>
        </form>
        <p className={styles.examples}>
          Try a demo number:{' '}
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              className={styles.example}
              onClick={() => {
                setInput(ex);
                check(ex);
              }}
            >
              {ex}
            </button>
          ))}
        </p>
      </Card>

      <div aria-live="polite">
        {error && (
          <div className={styles.error}>
            <ErrorMessage
              error={error}
              title={
                error.code === 'VEHICLE_NOT_FOUND' ? 'Vehicle not found' : 'Could not check status'
              }
            />
          </div>
        )}
        {result && <VehicleResult result={result} />}
      </div>
    </>
  );
}
