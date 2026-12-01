import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';

import { AuthLayout } from '../components/AuthLayout.jsx';
import { Button } from '../components/Button.jsx';
import { ErrorMessage } from '../components/ErrorMessage.jsx';
import { Field } from '../components/Field.jsx';
import { useAuth } from '../context/useAuth.js';
import styles from './LoginPage.module.css';

export function LoginPage() {
  const { status, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  // Where to go after logging in: the protected page that sent us here, or home.
  const from = location.state?.from;
  const destination = from ? `${from.pathname}${from.search ?? ''}` : '/';

  if (status === 'authenticated' && !busy) return <Navigate to={destination} replace />;

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(email, password);
      navigate(destination, { replace: true, state: from?.state });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Log in"
      lead={from ? 'Please log in to continue.' : 'Welcome back.'}
      footer={
        <>
          New to InsureWise?{' '}
          <Link to="/register" state={location.state}>
            Create an account
          </Link>
        </>
      }
    >
      <form className={styles.form} onSubmit={handleSubmit}>
        <ErrorMessage error={error} title="Could not log in" />
        <Field label="Email" required>
          {(props) => (
            <input
              {...props}
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label="Password" required>
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" busy={busy}>
          Log in
        </Button>
        <p className={styles.demo}>
          Demo account: <code>demo@insurewise.in</code> / <code>Password@123</code>
        </p>
      </form>
    </AuthLayout>
  );
}
