import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderPage } from '../test/render.jsx';
import { Header } from './Header.jsx';

describe('Header', () => {
  it('offers log in and sign up to guests', () => {
    renderPage(<Header />);
    expect(screen.getByRole('link', { name: 'Log in' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Sign up' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'My orders' })).not.toBeInTheDocument();
  });

  it('shows account links and logs out', async () => {
    const { user, authValue } = renderPage(<Header />, { route: '/orders', auth: 'authenticated' });
    expect(screen.getByRole('link', { name: 'My orders' })).toHaveAttribute('aria-current', 'page');
    await user.click(screen.getByRole('button', { name: /log out/i }));
    expect(authValue.logout).toHaveBeenCalledOnce();
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/$/);
  });

  it('has a menu button that reports whether the menu is open', async () => {
    const { user } = renderPage(<Header />);
    const button = screen.getByRole('button', { name: /menu/i });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    await user.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
  });
});
