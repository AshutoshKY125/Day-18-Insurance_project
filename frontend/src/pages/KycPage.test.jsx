import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { getKycRequirements, getMyKyc, newChallenge, startKyc } from '../api/kyc.js';
import { kycRequirements, rejectedKyc } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { KycPage } from './KycPage.jsx';

vi.mock('../api/kyc.js', () => ({
  getKycRequirements: vi.fn(),
  getMyKyc: vi.fn(),
  startKyc: vi.fn(),
  deleteKyc: vi.fn(),
  uploadIdDocument: vi.fn(),
  newChallenge: vi.fn(),
  uploadSelfie: vi.fn(),
  submitKyc: vi.fn(),
}));

const notStarted = Object.assign(new Error('Not started'), { status: 404 });
const draft = {
  ...rejectedKyc,
  status: 'draft',
  status_label: 'Not submitted yet',
  files: [rejectedKyc.files.find((f) => f.kind === 'id_front')],
  missing: ['selfie'],
  can_edit: true,
  can_submit: false,
  challenge: null,
  reasons: [],
};

function setup(current) {
  getKycRequirements.mockResolvedValue(kycRequirements);
  if (current) getMyKyc.mockResolvedValue(current);
  else getMyKyc.mockRejectedValue(notStarted);
  return renderPage(<KycPage />, { auth: 'authenticated' });
}

afterEach(() => vi.unstubAllGlobals());

describe('KycPage (e-KYC wizard)', () => {
  it('step 1 checks the details and the consent before starting', async () => {
    const { user } = setup(null);
    expect(await screen.findByText(/step 1 of 4: your details/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /continue/i }));
    expect(startKyc).not.toHaveBeenCalled();
    expect(screen.getByText(/please give your consent/i)).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Aadhaar card' })).toBeInTheDocument();
  });

  it('step 3 shows the random gesture and explains a refused camera', async () => {
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: {
        getUserMedia: vi.fn(() =>
          Promise.reject(Object.assign(new Error('no'), { name: 'NotAllowedError' })),
        ),
      },
    });
    newChallenge.mockResolvedValue({
      ...draft,
      challenge: {
        code: 'two_fingers',
        text: 'Hold up two fingers (a V sign) next to your face',
        expires_at: '2099-01-01T00:00:00Z',
      },
    });
    const { user } = setup(draft);
    expect(await screen.findByText(/step 3 of 4: live selfie/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /show my gesture/i }));
    expect(await screen.findByText(/hold up two fingers/i)).toBeInTheDocument();
    expect(await screen.findByText(/camera permission was refused/i)).toBeInTheDocument();
  });

  it('a rejection lists the reasons and lets the customer start again', async () => {
    const { user } = setup(rejectedKyc);
    expect(
      await screen.findByText(/date of birth you entered does not match/i),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    expect(screen.getByText(/step 1 of 4/i)).toBeInTheDocument();
  });
});
