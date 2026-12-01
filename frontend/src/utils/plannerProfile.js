/**
 * The planner form keeps what the person typed (rupee TEXT, "yes"/"no" choices). This
 * module validates each wizard step and converts the whole form into coverage-advisor's
 * ProfileIn (integers, money in paise) only at the very end.
 */

import { rupeesToPaise } from './money.js';

export const INITIAL_PLANNER_FORM = {
  age: '',
  city_tier: 'metro',
  smoker: false,
  pre_existing_conditions: false,
  has_spouse: false,
  spouse_income: '',
  children_ages: [],
  dependent_parents: '0',
  annual_income: '',
  monthly_expenses: '',
  home_loan: '',
  other_loans: '',
  future_goals: '',
  liquid_savings: '',
  existing_life_cover: '',
  existing_health_cover: '',
  employer_health_cover: '',
  owns_car: false,
  car_age_years: '',
  owns_bike: false,
  bike_age_years: '',
};

const MONEY_FIELDS = {
  spouse_income: 'spouse_annual_income_paise',
  annual_income: 'annual_income_paise',
  monthly_expenses: 'monthly_expenses_paise',
  home_loan: 'home_loan_paise',
  other_loans: 'other_loans_paise',
  future_goals: 'future_goals_paise',
  liquid_savings: 'liquid_savings_paise',
  existing_life_cover: 'existing_life_cover_paise',
  existing_health_cover: 'existing_health_cover_paise',
  employer_health_cover: 'employer_health_cover_paise',
};

const REQUIRED_MONEY = ['annual_income', 'monthly_expenses'];

function wholeNumber(value, min, max) {
  if (!/^\d+$/.test(String(value).trim())) return null;
  const n = Number(value);
  return n >= min && n <= max ? n : null;
}

/** Errors for one wizard step (0-3), as { field: message }. */
export function validatePlannerStep(step, form) {
  const errors = {};
  if (step === 0) {
    if (wholeNumber(form.age, 18, 60) === null) errors.age = 'Enter your age: 18 to 60.';
  }
  if (step === 1) {
    if (form.has_spouse && form.spouse_income && rupeesToPaise(form.spouse_income) === null)
      errors.spouse_income = 'Enter an amount in rupees, or leave it empty.';
    form.children_ages.forEach((age, i) => {
      if (wholeNumber(age, 0, 40) === null) errors[`child_${i}`] = 'Age 0 to 40.';
    });
  }
  if (step === 2) {
    for (const field of [
      'annual_income',
      'monthly_expenses',
      'home_loan',
      'other_loans',
      'future_goals',
      'liquid_savings',
    ]) {
      const value = form[field];
      if (REQUIRED_MONEY.includes(field) && !String(value).trim()) {
        errors[field] = 'Required. Enter 0 if none.';
      } else if (String(value).trim() && rupeesToPaise(value) === null) {
        errors[field] = 'Enter an amount in rupees, like 12,00,000.';
      }
    }
  }
  if (step === 3) {
    for (const field of ['existing_life_cover', 'existing_health_cover', 'employer_health_cover']) {
      if (String(form[field]).trim() && rupeesToPaise(form[field]) === null)
        errors[field] = 'Enter an amount in rupees, or leave it empty.';
    }
    if (form.owns_car && wholeNumber(form.car_age_years, 0, 40) === null)
      errors.car_age_years = 'Car age in years: 0 to 40.';
    if (form.owns_bike && wholeNumber(form.bike_age_years, 0, 40) === null)
      errors.bike_age_years = 'Bike age in years: 0 to 40.';
  }
  return errors;
}

/** The whole form -> ProfileIn for POST /advisor/plans. Call only after validation. */
export function toProfile(form) {
  const profile = {
    age: Number(form.age),
    city_tier: form.city_tier,
    smoker: form.smoker,
    pre_existing_conditions: form.pre_existing_conditions,
    has_spouse: form.has_spouse,
    children_ages: form.children_ages.map(Number),
    dependent_parents: Number(form.dependent_parents),
    owns_car: form.owns_car,
    car_age_years: form.owns_car ? Number(form.car_age_years) : 0,
    owns_bike: form.owns_bike,
    bike_age_years: form.owns_bike ? Number(form.bike_age_years) : 0,
  };
  for (const [field, apiName] of Object.entries(MONEY_FIELDS)) {
    profile[apiName] = rupeesToPaise(form[field]) ?? 0; // empty optional amount -> 0
  }
  // The API rejects spouse income without a spouse (a cross-field rule), so never send it.
  if (!form.has_spouse) profile.spouse_annual_income_paise = 0;
  return profile;
}
