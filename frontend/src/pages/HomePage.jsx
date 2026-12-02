import { Link } from 'react-router-dom';

import { Button } from '../components/Button.jsx';
import { useDocumentTitle } from '../hooks/useDocumentTitle.js';
import styles from './HomePage.module.css';

const FEATURES = [
  {
    to: '/smart-search',
    icon: '🔎',
    title: 'Search in plain English',
    text: 'Describe what you need, like "cover for my parents under 25k with no co-pay". Every match is explained with the exact brochure lines.',
    action: 'Try smart search',
    featured: true,
  },
  {
    to: '/policy-decoder',
    icon: '📄',
    title: 'Decode your policy',
    text: 'Upload a health or motor policy PDF. We pull out the waiting periods, co-pays, caps and exclusions buried in the fine print.',
    action: 'Decode a policy',
  },
  {
    to: '/vehicle-check',
    icon: '🚗',
    title: 'Check vehicle insurance',
    text: 'Enter a car or bike registration number to see whether it is insured, until when, and what to do next. No login needed.',
    action: 'Check a vehicle',
  },
  {
    to: '/planner',
    icon: '🧮',
    title: 'How much cover do I need?',
    text: 'Answer a few questions about your life and money. Get a plain-language plan for term life, health and motor cover.',
    action: 'Plan my cover',
  },
  {
    to: '/policies',
    icon: '🛡️',
    title: 'Compare and buy',
    text: 'Browse health, car, bike and term life policies, compare them side by side, and buy in a few steps.',
    action: 'Browse policies',
  },
];

export function HomePage() {
  useDocumentTitle('Insurance, explained plainly');
  return (
    <>
      <section className={styles.hero} aria-labelledby="hero-title">
        <p className={styles.eyebrow}>Health · Motor · Term life</p>
        <h1 id="hero-title" className={styles.title}>
          Insurance, explained plainly.
        </h1>
        <p className={styles.lead}>
          Understand what your policy really covers, check any vehicle&apos;s insurance, and work
          out how much cover you need, without sales talk.
        </p>
        <div className={styles.actions}>
          <Button to="/planner">Plan my cover</Button>
          <Button to="/smart-search" variant="secondary">
            Search in plain English
          </Button>
        </div>
      </section>

      <section aria-labelledby="features-title">
        <h2 id="features-title" className="visually-hidden">
          What you can do
        </h2>
        <ul className={styles.grid}>
          {FEATURES.map((f) => (
            <li key={f.to} className={`${styles.feature} ${f.featured ? styles.featured : ''}`}>
              <span className={styles.icon} aria-hidden="true">
                {f.icon}
              </span>
              <h3>{f.title}</h3>
              <p>{f.text}</p>
              <Link to={f.to} className={styles.link}>
                {f.action} <span aria-hidden="true">→</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
