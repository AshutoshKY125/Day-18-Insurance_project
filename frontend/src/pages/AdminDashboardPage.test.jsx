import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getOrderStats, getPaymentStats, getUserStats } from '../api/admin.js';
import { RequireAdmin } from '../components/RequireAdmin.jsx';
import { adminOrderStats, adminPaymentStats, adminUserStats } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { AdminDashboardPage } from './AdminDashboardPage.jsx';

vi.mock('../api/admin.js', () => ({
  getUserStats: vi.fn(),
  getOrderStats: vi.fn(),
  getPaymentStats: vi.fn(),
}));

const page = (
  <RequireAdmin>
    <AdminDashboardPage />
  </RequireAdmin>
);

describe('AdminDashboardPage', () => {
  it('shows the headline numbers, status counts and newest users', async () => {
    getUserStats.mockResolvedValue(adminUserStats);
    getOrderStats.mockResolvedValue(adminOrderStats);
    getPaymentStats.mockResolvedValue(adminPaymentStats);
    renderPage(page, { auth: 'authenticated', role: 'admin' });

    const orders = (await screen.findByText('Orders', { selector: 'p' })).parentElement;
    expect(within(orders).getByText(String(adminOrderStats.orders_total))).toBeInTheDocument();
    expect(screen.getByText('Policies issued').nextSibling).toHaveTextContent(
      String(adminOrderStats.policies_issued),
    );
    expect(screen.getByRole('heading', { name: /orders by status/i })).toBeInTheDocument();
    expect(screen.getByText(adminUserStats.recent[0].email)).toBeInTheDocument();
  });

  it('refuses customers without calling the admin APIs', () => {
    renderPage(page, { auth: 'authenticated', role: 'customer' });
    expect(screen.getByText(/administrators only/i)).toBeInTheDocument();
    expect(getOrderStats).not.toHaveBeenCalled();
  });
});
