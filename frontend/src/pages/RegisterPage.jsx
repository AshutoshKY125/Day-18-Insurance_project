import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';

import { AuthLayout } from '../components/AuthLayout.jsx';
import { Button } from '../components/Button.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { useAuth } from '../context/useAuth.js';
import { validateRegistration } from '../utils/validation.js';
import styles from './RegisterPage.module.css';

const EMPTY = { full_name: '', email: '', phone: '', password: '' };

export function RegisterPage() {
  const { status, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const from = location.state?.from;
  const destination = from ? `${from.pathname}${from.search ?? ''}` : '/';

  if (status === 'authenticated' && !busy) return <Navigate to={destination} replace />;

  const set = (name) => (event) => setValues((v) => ({ ...v, [name]: event.target.value }));

  async function handleSubmit(event) {
    event.preventDefault();
    const found = validateRegistration(values);
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setError(null);
    setBusy(true);
    try {
      await register({
        full_name: values.full_name.trim(),
        email: values.email.trim(),
        password: values.password,
        phone: values.phone || null,
      });
      navigate(destination, { replace: true, state: from?.state });
    } catch (err) {
      if (err.code === 'EMAIL_TAKEN') setErrors({ email: err.message });
      else setError(err);
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Create your account"
      lead="Save your policy reports and plans, and buy policies."
      footer={
        <>
          Already have an account?{' '}
          <Link to="/login" state={location.state}>
            Log in
          </Link>
        </>
      }
    >
      <form className={styles.form} onSubmit={handleSubmit} noValidate>
        <ErrorMessage error={error} title="Could not create your account" />
        <Field label="Full name" required error={errors.full_name}>
          {(props) => (
            <input
              {...props}
              autoComplete="name"
              value={values.full_name}
              onChange={set('full_name')}
            />
          )}
        </Field>
        <Field label="Email" required error={errors.email}>
          {(props) => (
            <input
              {...props}
              type="email"
              autoComplete="email"
              value={values.email}
              onChange={set('email')}
            />
          )}
        </Field>
        <Field label="Mobile number" hint="Optional. 10 digits, without +91." error={errors.phone}>
          {(props) => (
            <input
              {...props}
              type="tel"
              inputMode="numeric"
              autoComplete="tel-national"
              maxLength={10}
              value={values.phone}
              onChange={set('phone')}
            />
          )}
        </Field>
        <Field
          label="Password"
          required
          hint="At least 8 characters, with a letter and a number."
          error={errors.password}
        >
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="new-password"
              value={values.password}
              onChange={set('password')}
            />
          )}
        </Field>
        <Button type="submit" busy={busy}>
          Create account
        </Button>
      </form>
    </AuthLayout>
  );
}
