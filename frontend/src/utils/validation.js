/**
 * Client-side form checks. Each mirrors a server rule so most mistakes are caught before a
 * round trip; the server still validates everything (never trust the client).
 * Every function returns { fieldName: 'message' }: an empty object means valid.
 */

import { ageOn, todayIst } from './dates.js';

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const INDIAN_MOBILE = /^[6-9]\d{9}$/; // same pattern as auth-service and order-service

/** Mirrors auth-service RegisterRequest. */
export function validateRegistration(values) {
  const errors = {};
  if (values.full_name.trim().length < 2) errors.full_name = 'Please enter your full name.';
  if (!EMAIL.test(values.email.trim())) errors.email = 'Please enter a valid email address.';
  if (values.phone && !INDIAN_MOBILE.test(values.phone))
    errors.phone = 'A 10-digit Indian mobile number starting with 6, 7, 8 or 9.';
  if (values.password.length < 8) errors.password = 'At least 8 characters.';
  else if (!/[A-Za-z]/.test(values.password) || !/\d/.test(values.password))
    errors.password = 'Use at least one letter and one number.';
  return errors;
}

/** Mirrors order-service Proposer / Nominee / vehicle number rules. */
export function validateProposer(values, { needsNominee, needsVehicle }) {
  const errors = {};
  if (values.full_name.trim().length < 2) errors.full_name = 'Please enter the full name.';
  if (!values.date_of_birth) errors.date_of_birth = 'Please enter the date of birth.';
  else if (values.date_of_birth > todayIst() || values.date_of_birth < '1920-01-01')
    errors.date_of_birth = 'Please check the date of birth.';
  else if (ageOn(values.date_of_birth) < 18)
    errors.date_of_birth = 'The policyholder must be at least 18.';
  if (!INDIAN_MOBILE.test(values.phone))
    errors.phone = 'A 10-digit Indian mobile number starting with 6, 7, 8 or 9.';
  if (needsNominee) {
    if (values.nominee_name.trim().length < 2)
      errors.nominee_name = 'Who should receive the payout?';
    if (!values.nominee_relationship) errors.nominee_relationship = 'Please choose a relationship.';
  }
  if (needsVehicle && !/^[A-Z0-9]{6,12}$/.test(values.vehicle_registration_number))
    errors.vehicle_registration_number = 'Enter the registration number, e.g. MH12AB1234.';
  return errors;
}
