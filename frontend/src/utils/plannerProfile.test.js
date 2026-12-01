import { describe, expect, it } from 'vitest';

import { INITIAL_PLANNER_FORM, toProfile, validatePlannerStep } from './plannerProfile.js';

describe('validatePlannerStep', () => {
  it('requires an age between 18 and 60', () => {
    expect(validatePlannerStep(0, { ...INITIAL_PLANNER_FORM, age: '17' })).toHaveProperty('age');
    expect(validatePlannerStep(0, { ...INITIAL_PLANNER_FORM, age: '29' })).toEqual({});
  });

  it('requires income and expenses but not the optional amounts', () => {
    const errors = validatePlannerStep(2, INITIAL_PLANNER_FORM);
    expect(Object.keys(errors).sort()).toEqual(['annual_income', 'monthly_expenses']);
  });

  it('rejects text that is not an amount', () => {
    const form = { ...INITIAL_PLANNER_FORM, annual_income: 'ten lakh', monthly_expenses: '0' };
    expect(validatePlannerStep(2, form)).toHaveProperty('annual_income');
  });
});

describe('toProfile', () => {
  it('converts rupee text to integer paise and fills optional amounts with 0', () => {
    const profile = toProfile({
      ...INITIAL_PLANNER_FORM,
      age: '29',
      annual_income: '18,00,000',
      monthly_expenses: '60000',
      children_ages: ['2', '5'],
    });
    expect(profile).toMatchObject({
      age: 29,
      annual_income_paise: 180_000_000,
      monthly_expenses_paise: 6_000_000,
      home_loan_paise: 0,
      children_ages: [2, 5],
      dependent_parents: 0,
    });
  });

  it('never sends spouse income without a spouse (the API rejects that combination)', () => {
    const profile = toProfile({
      ...INITIAL_PLANNER_FORM,
      age: '29',
      annual_income: '1',
      monthly_expenses: '1',
      has_spouse: false,
      spouse_income: '5,00,000',
    });
    expect(profile.spouse_annual_income_paise).toBe(0);
  });
});
