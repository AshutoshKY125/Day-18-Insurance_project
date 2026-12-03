import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { getKycApplication, getKycImage, reviewKyc } from '../api/admin.js';
import { adminKyc } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { AdminKycPage } from './AdminKycPage.jsx';

vi.mock('../api/admin.js', () => ({
  getKycApplication: vi.fn(),
  getKycImage: vi.fn(),
  reviewKyc: vi.fn(),
  reverifyKyc: vi.fn(),
}));

function setup() {
  getKycApplication.mockResolvedValue(adminKyc);
  getKycImage.mockResolvedValue({ blob: new Blob(['x'], { type: 'image/jpeg' }) });
  URL.createObjectURL = vi.fn(() => 'blob:img');
  URL.revokeObjectURL = vi.fn();
  return renderPage(<AdminKycPage />, {
    route: `/admin/kyc/${adminKyc.id}`,
    path: '/admin/kyc/:kycId',
    auth: 'authenticated',
    role: 'admin',
  });
}

describe('AdminKycPage', () => {
  it('shows both images, the checks and the face result from the model', async () => {
    setup();
    expect(await screen.findByRole('img', { name: 'Live selfie' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'ID document, front' })).toBeInTheDocument();
    // Shown in the model summary and in the checks table.
    const face = new RegExp(`${adminKyc.ai.face.comparison} \\(`);
    expect(screen.getAllByText(face).length).toBeGreaterThan(0);
    const faceCheck = adminKyc.checks.find((c) => c.id === 'face_match');
    expect(screen.getByText(faceCheck.label)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /audit log/i })).toBeInTheDocument();
  });

  it('records a manual decision with a note', async () => {
    const { user } = setup();
    reviewKyc.mockResolvedValue({
      ...adminKyc,
      status: 'rejected',
      status_label: 'Not verified',
      can_decide: false,
      decided_by: 'admin:1',
      decided_at: '2026-12-03T10:00:00Z',
      review_note: 'Selfie is a different person.',
      reasons: ['Selfie is a different person.'],
    });
    await user.type(await screen.findByLabelText(/review note/i), 'Selfie is a different person.');
    await user.click(screen.getByRole('button', { name: 'REJECT' }));
    await user.click(screen.getByRole('button', { name: /yes, reject/i }));
    expect(reviewKyc).toHaveBeenCalledWith(adminKyc.id, {
      decision: 'reject',
      note: 'Selfie is a different person.',
    });
    expect(await screen.findByText(/decided by admin:1/i)).toBeInTheDocument();
  });
});
