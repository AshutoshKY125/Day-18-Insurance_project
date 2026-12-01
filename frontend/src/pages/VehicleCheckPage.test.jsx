import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/client.js';
import { insuranceStatus } from '../api/vehicles.js';
import { vehicleStatus } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { VehicleCheckPage } from './VehicleCheckPage.jsx';

vi.mock('../api/vehicles.js', () => ({ insuranceStatus: vi.fn() }));

describe('VehicleCheckPage', () => {
  it('normalises the number, looks it up and shows the status as text', async () => {
    insuranceStatus.mockResolvedValue(vehicleStatus);
    const { user } = renderPage(<VehicleCheckPage />, { route: '/vehicle-check' });

    await user.type(screen.getByLabelText(/registration number/i), 'mh-12 ab 1234');
    await user.click(screen.getByRole('button', { name: /check status/i }));

    expect(insuranceStatus).toHaveBeenCalledWith('MH12AB1234');
    expect(await screen.findByText('Insured')).toBeInTheDocument(); // status is words, not only colour
    expect(screen.getByText(/89/)).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/vehicle-check?number=MH12AB1234');
  });

  it('catches an impossible number without calling the server', async () => {
    const { user } = renderPage(<VehicleCheckPage />);
    await user.type(screen.getByLabelText(/registration number/i), 'HELLO');
    await user.click(screen.getByRole('button', { name: /check status/i }));
    expect(screen.getByText(/does not look like a registration number/i)).toBeInTheDocument();
    expect(insuranceStatus).not.toHaveBeenCalled();
  });

  it('explains a vehicle that is not on record', async () => {
    insuranceStatus.mockRejectedValue(
      new ApiError({
        status: 404,
        code: 'VEHICLE_NOT_FOUND',
        message: 'No vehicle with that number.',
      }),
    );
    const { user } = renderPage(<VehicleCheckPage />);
    await user.click(screen.getByRole('button', { name: 'TN09XY9999' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/vehicle not found/i);
  });
});
