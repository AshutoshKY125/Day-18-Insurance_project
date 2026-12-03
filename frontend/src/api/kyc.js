/** kyc-service via the gateway: /api/v1/kyc/... (login required). */

import { request } from './client.js';

const UPLOAD_TIMEOUT_MS = 60_000;

export const getKycRequirements = (options) => request('/kyc/requirements', options);

/** My latest application; rejects with 404 KYC_NOT_STARTED when there is none. */
export const getMyKyc = (options) => request('/kyc/me', options);

export const startKyc = (body) => request('/kyc/applications', { method: 'POST', body });

export const deleteKyc = (id) =>
  request(`/kyc/applications/${encodeURIComponent(id)}`, { method: 'DELETE' });

/** @param {'front'|'back'} side */
export function uploadIdDocument(id, file, side = 'front') {
  const form = new FormData();
  form.append('file', file);
  form.append('side', side);
  return request(`/kyc/applications/${encodeURIComponent(id)}/id-document`, {
    method: 'POST',
    body: form,
    timeoutMs: UPLOAD_TIMEOUT_MS,
  });
}

/** A new random liveness gesture for the selfie. */
export const newChallenge = (id) =>
  request(`/kyc/applications/${encodeURIComponent(id)}/challenge`, { method: 'POST' });

/** @param {Blob} photo the captured webcam frame (JPEG) */
export function uploadSelfie(id, challengeCode, photo) {
  const form = new FormData();
  form.append('file', photo, 'selfie.jpg');
  form.append('challenge_code', challengeCode);
  return request(`/kyc/applications/${encodeURIComponent(id)}/selfie`, {
    method: 'POST',
    body: form,
    timeoutMs: UPLOAD_TIMEOUT_MS,
  });
}

export const submitKyc = (id) =>
  request(`/kyc/applications/${encodeURIComponent(id)}/submit`, { method: 'POST' });
