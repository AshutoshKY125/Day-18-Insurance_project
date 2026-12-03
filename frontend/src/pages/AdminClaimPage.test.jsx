import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { decideClaim, getAdminClaim } from '../api/admin.js';
import { adminClaim } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { AdminClaimPage } from './AdminClaimPage.jsx';

vi.mock('../api/admin.js', () => ({
  getAdminClaim: vi.fn(),
  decideClaim: vi.fn(),
  reassessClaim: vi.fn(),
  downloadAdminClaimDocument: vi.fn(),
}));

function setup(claim = adminClaim) {
  getAdminClaim.mockResolvedValue(claim);
  return renderPage(<AdminClaimPage />, {
    route: `/admin/claims/${claim.id}`,
    path: '/admin/claims/:claimId',
    auth: 'authenticated',
    role: 'admin',
  });
}

describe('AdminClaimPage (validator dashboard)', () => {
  it('shows the AI verdict, confidence, evidence and unverified quotes', async () => {
    setup();
    expect(await screen.findByText('✗ REJECT')).toBeInTheDocument();
    expect(screen.getByRole('meter', { name: /ai confidence/i })).toHaveAttribute(
      'aria-valuenow',
      String(adminClaim.assessment.confidence),
    );
    expect(screen.getByText(adminClaim.assessment.reasons[0].title)).toBeInTheDocument();
    expect(screen.getAllByText(/found in source/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/not found in source/i).length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { name: /system checks/i })).toBeInTheDocument();
  });

  it('needs a note, asks for confirmation, then records the decision', async () => {
    const { user } = setup();
    decideClaim.mockResolvedValue({
      ...adminClaim,
      status: 'rejected',
      status_label: 'Rejected',
      can_decide: false,
      decision_note: 'Pre-existing diabetes was not disclosed.',
      decided_at: '2026-12-03T07:00:00Z',
    });
    await user.click(await screen.findByRole('button', { name: 'REJECT' }));
    await user.click(screen.getByRole('button', { name: /yes, reject/i }));
    expect(decideClaim).not.toHaveBeenCalled();
    expect(screen.getByText(/at least 10 characters/i)).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/note to the customer/i),
      'Pre-existing diabetes was not disclosed.',
    );
    await user.click(screen.getByRole('button', { name: 'REJECT' }));
    await user.click(screen.getByRole('button', { name: /yes, reject/i }));
    expect(decideClaim).toHaveBeenCalledWith(adminClaim.id, {
      decision: 'reject',
      note: 'Pre-existing diabetes was not disclosed.',
    });
    expect(await screen.findByText('Rejected')).toBeInTheDocument();
  });
});
