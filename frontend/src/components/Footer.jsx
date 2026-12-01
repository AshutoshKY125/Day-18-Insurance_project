import styles from './Footer.module.css';

/** Site footer, with the honest disclaimer this learning project needs. */
export function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={styles.inner}>
        <p>
          <strong>InsureWise</strong> is a learning project. All insurers, products, vehicles and
          people are fictional, and payments are simulated: no real money moves.
        </p>
        <p className={styles.muted}>
          Nothing here is financial advice. Always read your policy wording before you buy.
        </p>
      </div>
    </footer>
  );
}
