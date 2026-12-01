import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ApiError } from '../api/client.js';
import { renderPage } from '../test/render.jsx';
import { RegisterPage } from './RegisterPage.jsx';

describe('RegisterPage', () => {
  it('checks the form before sending it', async () => {
    const { user, authValue } = renderPage(<RegisterPage />);
    await user.type(screen.getByLabelText(/full name/i), 'A');
    await user.type(screen.getByLabelText(/^email/i), 'not-an-email');
    await user.type(screen.getByLabelText(/mobile/i), '12345');
    await user.type(screen.getByLabelText(/password/i), 'password');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(screen.getByText(/enter your full name/i)).toBeInTheDocument();
    expect(screen.getByText(/valid email/i)).toBeInTheDocument();
    expect(screen.getByText(/10-digit indian mobile/i)).toBeInTheDocument();
    expect(screen.getByText(/one letter and one number/i)).toBeInTheDocument();
    expect(authValue.register).not.toHaveBeenCalled();
  });

  it('registers and shows "email taken" next to the email field', async () => {
    const { user, authValue } = renderPage(<RegisterPage />);
    authValue.register.mockRejectedValue(
      new ApiError({
        status: 409,
        code: 'EMAIL_TAKEN',
        message: 'That email is already registered.',
      }),
    );
    await user.type(screen.getByLabelText(/full name/i), '  Asha   Rao ');
    await user.type(screen.getByLabelText(/^email/i), 'asha@example.in');
    await user.type(screen.getByLabelText(/password/i), 'Password1');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(authValue.register).toHaveBeenCalledWith({
      full_name: 'Asha   Rao',
      email: 'asha@example.in',
      password: 'Password1',
      phone: null,
    });
    expect(await screen.findByLabelText(/^email/i)).toHaveAccessibleDescription(
      'That email is already registered.',
    );
  });
});
