import { useState } from 'react';

import { getMessage, listInbox } from '../api/notifications.js';
import { Card } from '../components/Card.jsx';
import { EmptyState } from '../components/EmptyState.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Loading } from '../components/Loading.jsx';
import { PageHeader } from '../components/PageHeader.jsx';
import { useApi } from '../hooks/useApi.js';
import { formatDateTime } from '../utils/dates.js';
import styles from './InboxPage.module.css';

/**
 * In this demo, emails are not really sent: notification-service stores them, and this
 * page is where you "read your email". The text version is shown (never the HTML version
 * via dangerouslySetInnerHTML, which would let any injected markup run in our page).
 */
export function InboxPage() {
  const inbox = useApi((signal) => listInbox({ signal }), []);
  const [openId, setOpenId] = useState(null);
  const message = useApi(
    (signal) => (openId ? getMessage(openId, { signal }) : Promise.resolve(null)),
    [openId],
  );

  return (
    <>
      <PageHeader
        title="Inbox"
        lead="Emails we would send you: welcome, policy documents, receipts and refunds."
      />
      {inbox.loading && <Loading label="Loading messages…" />}
      {inbox.error && <ErrorMessage error={inbox.error} onRetry={inbox.reload} />}
      {inbox.data && inbox.data.items.length === 0 && (
        <EmptyState title="No messages yet">
          <p>Messages appear here after you sign up, buy or cancel a policy.</p>
        </EmptyState>
      )}
      {inbox.data && inbox.data.items.length > 0 && (
        <div className={styles.layout}>
          <ul className={styles.list} aria-label="Messages">
            {inbox.data.items.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  className={styles.item}
                  aria-current={openId === m.id ? 'true' : undefined}
                  onClick={() => setOpenId(m.id)}
                >
                  <span className={styles.subject}>{m.subject}</span>
                  <span className={styles.preview}>{m.preview}</span>
                  <span className={styles.date}>{formatDateTime(m.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>

          <Card as="section" aria-label="Message" className={styles.reader} aria-live="polite">
            {!openId && <p className={styles.hint}>Choose a message to read it.</p>}
            {openId && message.loading && <Loading label="Opening message…" />}
            {message.error && <ErrorMessage error={message.error} onRetry={message.reload} />}
            {message.data && (
              <article>
                <h2 className={styles.readerTitle}>{message.data.subject}</h2>
                <p className={styles.date}>{formatDateTime(message.data.created_at)}</p>
                <pre className={styles.body}>{message.data.body_text}</pre>
              </article>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
