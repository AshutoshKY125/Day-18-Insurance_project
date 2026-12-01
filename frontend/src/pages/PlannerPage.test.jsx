import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { createPlan } from '../api/advisor.js';
import { coveragePlan } from '../test/fixtures.js';
import { renderPage } from '../test/render.jsx';
import { PlannerPage } from './PlannerPage.jsx';

vi.mock('../api/advisor.js', () => ({ createPlan: vi.fn() }));

describe('PlannerPage', () => {
  it('walks through the steps and sends money as paise', async () => {
    createPlan.mockResolvedValue(coveragePlan);
    const { user } = renderPage(<PlannerPage />, { route: '/planner' });
    const next = () => user.click(screen.getByRole('button', { name: /next/i }));

    // Step 1: validation stops us until the age is valid.
    await next();
    expect(screen.getByText(/enter your age/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/your age/i), '29');
    await next();

    // Step 2
    expect(screen.getByRole('heading', { name: /step 2 of 4/i })).toHaveFocus();
    await user.click(screen.getByLabelText(/married/i));
    await user.selectOptions(screen.getByLabelText('Children'), '1');
    await user.type(screen.getByLabelText(/age of child 1/i), '2');
    await next();

    // Step 3
    await user.type(screen.getByLabelText(/yearly income/i), '18,00,000');
    await user.type(screen.getByLabelText(/spending per month/i), '60,000');
    await next();

    // Step 4
    await user.type(screen.getByLabelText(/from your employer/i), '3,00,000');
    await user.click(screen.getByRole('button', { name: /show my plan/i }));

    expect(createPlan).toHaveBeenCalledOnce();
    expect(createPlan.mock.calls[0][0]).toMatchObject({
      age: 29,
      has_spouse: true,
      spouse_annual_income_paise: 0,
      children_ages: [2],
      annual_income_paise: 180_000_000,
      monthly_expenses_paise: 6_000_000,
      employer_health_cover_paise: 30_000_000,
    });
    expect(await screen.findByRole('heading', { name: coveragePlan.headline })).toBeInTheDocument();
    expect(screen.getByText('₹1.5 crore')).toBeInTheDocument();
    // Catalogue was down: the plan still shows, with a note instead of products.
    expect(screen.getByText(/suggestions are unavailable/i)).toBeInTheDocument();
  });
});
