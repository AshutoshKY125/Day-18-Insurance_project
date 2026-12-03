import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

import { searchPolicies } from '../api/search.js';
import { Alert } from '../components/Alert.jsx';
import { Badge } from '../components/Badge.jsx';
import { Button } from '../components/Button.jsx';
import { Card } from '../components/Card.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { SearchResultCard } from '../components/SearchResultCard.jsx';
import { formatInr } from '../utils/money.js';
import styles from './SmartSearchPage.module.css';

const EXAMPLES = [
  'Health insurance for my parents under 25k with no co-pay and short waiting period',
  'Family floater with maternity cover and OPD',
  'Car insurance with zero depreciation and engine protection under 20000',
  'Term plan with critical illness rider and monthly income payout',
];
const MIN_CHARS = 3;
const MAX_CHARS = 300;

const label = (key) => key.replaceAll('_', ' ');

/** What the search understood, shown as chips so the user can check it. */
function IntentChips({ intent }) {
  const chips = [];
  if (intent.category) chips.push(label(intent.category));
  if (intent.plan_type) chips.push(label(intent.plan_type));
  if (intent.max_premium_paise)
    chips.push(`up to ${formatInr(intent.max_premium_paise, { whole: true })}`);
  chips.push(...intent.requirements.map(label));
  if (chips.length === 0) return null;
  return (
    <p className={styles.chips}>
      <span className={styles.muted}>We understood:</span>
      {chips.map((chip) => (
        <Badge key={chip}>{chip}</Badge>
      ))}
    </p>
  );
}

export function SmartSearchPage() {
  const [params, setParams] = useSearchParams();
  const [input, setInput] = useState(params.get('q') ?? '');
  const [inputError, setInputError] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function run(query) {
    const text = query.trim();
    if (text.length < MIN_CHARS) {
      setInputError('Describe what you need in a few words.');
      return;
    }
    setInputError(null);
    setError(null);
    setBusy(true);
    setParams({ q: text }, { replace: true });
    try {
      setData(await searchPolicies(text));
    } catch (err) {
      setData(null);
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Smart policy search"
        lead="Describe what you need in your own words. Every match is explained with the exact lines from the policy brochure."
      />
      <Card>
        <form
          className={styles.form}
          onSubmit={(event) => {
            event.preventDefault();
            run(input);
          }}
        >
          <Field label="What are you looking for?" error={inputError} className={styles.field}>
            {(props) => (
              <input
                {...props}
                type="search"
                value={input}
                maxLength={MAX_CHARS}
                onChange={(event) => setInput(event.target.value)}
                placeholder="e.g. health cover for my parents under 25k with no co-pay"
              />
            )}
          </Field>
          <Button type="submit" busy={busy}>
            Search
          </Button>
        </form>
        <div className={styles.examples}>
          <span className={styles.muted}>Try:</span>
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className={styles.example}
              onClick={() => {
                setInput(example);
                run(example);
              }}
            >
              {example}
            </button>
          ))}
        </div>
      </Card>

      <section aria-live="polite" aria-busy={busy} className={styles.results}>
        <ErrorMessage
          error={error}
          title={
            error?.code === 'UNSAFE_INPUT'
              ? 'Blocked by a safety check'
              : 'Search is not available right now'
          }
        />
        {data && (
          <>
            <IntentChips intent={data.intent} />
            {data.notes.map((note) => (
              <Alert key={note} tone="info">
                {note}
              </Alert>
            ))}
            {data.results.length === 0 ? (
              <p>No policies found. Try fewer requirements.</p>
            ) : (
              data.results.map((result) => (
                <SearchResultCard key={result.product_slug} result={result} />
              ))
            )}
            <p className={styles.muted}>
              {data.mode === 'ai'
                ? 'Summaries written by AI and checked against the brochure lines shown.'
                : 'Matched by rules on the policy data; no AI was used.'}
            </p>
          </>
        )}
      </section>
    </>
  );
}
