import { useState } from 'react';

import { askPolicy } from '../api/search.js';
import { Button } from './Button.jsx';
import { Card } from './Card.jsx';
import { ErrorMessage } from './ErrorMessage.jsx';
import { Field } from './Field.jsx';
import styles from './PolicyQA.module.css';

const SUGGESTIONS = ['Is there a co-payment?', 'What is the waiting period?', 'How do I claim?'];
const MIN_CHARS = 3;
const MAX_CHARS = 300;

/** "Ask about this policy": answers come only from the brochure, with the lines quoted. */
export function PolicyQA({ productSlug }) {
  const [question, setQuestion] = useState('');
  const [inputError, setInputError] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function ask(text) {
    const q = text.trim();
    if (q.length < MIN_CHARS) {
      setInputError('Type a question first.');
      return;
    }
    setInputError(null);
    setError(null);
    setBusy(true);
    try {
      setAnswer(await askPolicy(productSlug, q));
    } catch (err) {
      setAnswer(null);
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card as="section" aria-labelledby="qa-title">
      <h2 id="qa-title">Ask about this policy</h2>
      <p className={styles.muted}>Answers come only from this policy&apos;s brochure.</p>
      <form
        className={styles.form}
        onSubmit={(event) => {
          event.preventDefault();
          ask(question);
        }}
      >
        <Field label="Your question" error={inputError} className={styles.field}>
          {(props) => (
            <input
              {...props}
              type="text"
              value={question}
              maxLength={MAX_CHARS}
              onChange={(event) => setQuestion(event.target.value)}
            />
          )}
        </Field>
        <Button type="submit" busy={busy}>
          Ask
        </Button>
      </form>
      <div className={styles.suggestions}>
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            className={styles.suggestion}
            onClick={() => {
              setQuestion(s);
              ask(s);
            }}
          >
            {s}
          </button>
        ))}
      </div>
      <div aria-live="polite">
        <ErrorMessage
          error={error}
          title={
            error?.code === 'UNSAFE_INPUT'
              ? 'Blocked by a safety check'
              : 'Could not answer right now'
          }
        />
        {answer && (
          <div className={styles.answer}>
            <p>{answer.answer}</p>
            {answer.citations.map((line) => (
              <blockquote key={line.n} className={styles.quote}>
                &ldquo;{line.text}&rdquo;
                <cite className={styles.cite}>
                  {line.section}, line {line.n}
                </cite>
              </blockquote>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}
