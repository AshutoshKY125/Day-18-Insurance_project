/**
 * Contract tests: each feature module must call the gateway path and method that the
 * backend actually exposes (api-gateway/app/routing.py + each service's router). Page
 * tests mock these modules, so without this file a typo in a URL would go unnoticed.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import * as admin from './admin.js';
import * as advisor from './advisor.js';
import * as analyzer from './analyzer.js';
import * as auth from './auth.js';
import * as catalogue from './catalogue.js';
import * as claims from './claims.js';
import * as kyc from './kyc.js';
import * as notifications from './notifications.js';
import * as orders from './orders.js';
import * as search from './search.js';
import { clearTokens } from './tokens.js';
import * as vehicles from './vehicles.js';

let fetchMock;

beforeEach(() => {
  clearTokens();
  fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

/** [method, path + query] of the last fetch call. */
function lastCall() {
  const [url, init] = fetchMock.mock.calls.at(-1);
  const { pathname, search } = new URL(url);
  return [init.method, pathname.replace('/api/v1', '') + search];
}

describe.each([
  ['auth.register', () => auth.register({}), 'POST', '/auth/register'],
  ['auth.login', () => auth.login('a@b.in', 'x'), 'POST', '/auth/login'],
  ['auth.logout', () => auth.logout('r'), 'POST', '/auth/logout'],
  ['auth.me', () => auth.me(), 'GET', '/auth/me'],
  ['catalogue.categories', () => catalogue.listCategories(), 'GET', '/catalogue/categories'],
  ['catalogue.insurers', () => catalogue.listInsurers(), 'GET', '/catalogue/insurers'],
  [
    'catalogue.products',
    () => catalogue.listProducts({ category: 'health', page: 2 }),
    'GET',
    '/catalogue/products?category=health&page=2',
  ],
  ['catalogue.product', () => catalogue.getProduct('a-b'), 'GET', '/catalogue/products/a-b'],
  [
    'catalogue.compare',
    () => catalogue.compareProducts(['a', 'b']),
    'GET',
    '/catalogue/compare?slugs=a%2Cb',
  ],
  [
    'catalogue.quote',
    () => catalogue.quoteProduct('a-b', {}),
    'POST',
    '/catalogue/products/a-b/quote',
  ],
  [
    'vehicles.status',
    () => vehicles.insuranceStatus('MH12AB1234'),
    'GET',
    '/vehicles/MH12AB1234/insurance-status',
  ],
  [
    'analyzer.analyse',
    () => analyzer.analysePolicy(new File(['%PDF'], 'p.pdf')),
    'POST',
    '/analyzer/analyses',
  ],
  [
    'analyzer.list',
    () => analyzer.listAnalyses(3),
    'GET',
    '/analyzer/analyses?page=3&page_size=10',
  ],
  ['analyzer.get', () => analyzer.getAnalysis('id1'), 'GET', '/analyzer/analyses/id1'],
  [
    'analyzer.original',
    () => analyzer.downloadOriginal('id1'),
    'GET',
    '/analyzer/analyses/id1/original',
  ],
  ['analyzer.delete', () => analyzer.deleteAnalysis('id1'), 'DELETE', '/analyzer/analyses/id1'],
  ['advisor.create', () => advisor.createPlan({}), 'POST', '/advisor/plans'],
  ['advisor.list', () => advisor.listPlans(), 'GET', '/advisor/plans?page=1&page_size=10'],
  ['advisor.get', () => advisor.getPlan('p1'), 'GET', '/advisor/plans/p1'],
  ['advisor.delete', () => advisor.deletePlan('p1'), 'DELETE', '/advisor/plans/p1'],
  ['orders.create', () => orders.createOrder({}, 'k'), 'POST', '/orders'],
  ['orders.list', () => orders.listOrders(), 'GET', '/orders?page=1&page_size=10'],
  ['orders.get', () => orders.getOrder('o1'), 'GET', '/orders/o1'],
  ['orders.document', () => orders.downloadPolicyDocument('o1'), 'GET', '/orders/o1/document'],
  ['orders.retry', () => orders.retryPayment('o1'), 'POST', '/orders/o1/payment'],
  ['orders.cancel', () => orders.cancelOrder('o1'), 'POST', '/orders/o1/cancel'],
  ['payments.methods', () => orders.listPaymentMethods(), 'GET', '/payments/methods'],
  [
    'payments.confirm',
    () => orders.confirmPayment('pi_1', 'upi_test_success'),
    'POST',
    '/payments/intents/pi_1/confirm',
  ],
  ['notifications.inbox', () => notifications.listInbox(), 'GET', '/notifications'],
  ['notifications.get', () => notifications.getMessage('n1'), 'GET', '/notifications/n1'],
  ['admin.users', () => admin.getUserStats(), 'GET', '/auth/admin/stats'],
  ['admin.orderStats', () => admin.getOrderStats(), 'GET', '/orders/admin/stats'],
  ['admin.paymentStats', () => admin.getPaymentStats(), 'GET', '/payments/admin/stats'],
  [
    'admin.orders',
    () => admin.listAdminOrders({ status: 'issued', q: '', page: 2 }),
    'GET',
    '/orders/admin/orders?status=issued&page=2',
  ],
  ['admin.order', () => admin.getAdminOrder('o1'), 'GET', '/orders/admin/orders/o1'],
  [
    'admin.document',
    () => admin.downloadAdminPolicyDocument('o1'),
    'GET',
    '/orders/admin/orders/o1/document',
  ],
  ['admin.cancel', () => admin.cancelAdminOrder('o1'), 'POST', '/orders/admin/orders/o1/cancel'],
  [
    'admin.payments',
    () => admin.listAdminPayments({ page: 1 }),
    'GET',
    '/payments/admin/payments?page=1',
  ],
  ['claims.requirements', () => claims.getClaimRequirements(), 'GET', '/claims/requirements'],
  ['claims.create', () => claims.createClaim({}), 'POST', '/claims'],
  ['claims.list', () => claims.listClaims(2), 'GET', '/claims?page=2&page_size=10'],
  ['claims.get', () => claims.getClaim('c1'), 'GET', '/claims/c1'],
  ['claims.delete', () => claims.deleteClaim('c1'), 'DELETE', '/claims/c1'],
  [
    'claims.upload',
    () => claims.uploadClaimDocument('c1', 'fir', new File(['%PDF'], 'f.pdf')),
    'POST',
    '/claims/c1/documents',
  ],
  [
    'claims.removeDoc',
    () => claims.removeClaimDocument('c1', 'd1'),
    'DELETE',
    '/claims/c1/documents/d1',
  ],
  ['claims.submit', () => claims.submitClaim('c1'), 'POST', '/claims/c1/submit'],
  ['admin.claimStats', () => admin.getClaimStats(), 'GET', '/claims/admin/stats'],
  [
    'admin.claims',
    () => admin.listAdminClaims({ recommendation: 'reject', page: 1 }),
    'GET',
    '/claims/admin/claims?recommendation=reject&page=1',
  ],
  ['admin.claim', () => admin.getAdminClaim('c1'), 'GET', '/claims/admin/claims/c1'],
  ['admin.decide', () => admin.decideClaim('c1', {}), 'POST', '/claims/admin/claims/c1/decision'],
  ['admin.reassess', () => admin.reassessClaim('c1'), 'POST', '/claims/admin/claims/c1/reassess'],
  ['kyc.requirements', () => kyc.getKycRequirements(), 'GET', '/kyc/requirements'],
  ['kyc.me', () => kyc.getMyKyc(), 'GET', '/kyc/me'],
  ['kyc.start', () => kyc.startKyc({}), 'POST', '/kyc/applications'],
  ['kyc.delete', () => kyc.deleteKyc('k1'), 'DELETE', '/kyc/applications/k1'],
  [
    'kyc.id',
    () => kyc.uploadIdDocument('k1', new File(['x'], 'id.jpg')),
    'POST',
    '/kyc/applications/k1/id-document',
  ],
  ['kyc.challenge', () => kyc.newChallenge('k1'), 'POST', '/kyc/applications/k1/challenge'],
  [
    'kyc.selfie',
    () => kyc.uploadSelfie('k1', 'two_fingers', new Blob(['x'])),
    'POST',
    '/kyc/applications/k1/selfie',
  ],
  ['kyc.submit', () => kyc.submitKyc('k1'), 'POST', '/kyc/applications/k1/submit'],
  ['admin.kycStats', () => admin.getKycStats(), 'GET', '/kyc/admin/stats'],
  [
    'admin.kycList',
    () => admin.listKycApplications({ status: 'manual_review' }),
    'GET',
    '/kyc/admin/applications?status=manual_review',
  ],
  ['admin.kyc', () => admin.getKycApplication('k1'), 'GET', '/kyc/admin/applications/k1'],
  [
    'admin.kycImage',
    () => admin.getKycImage('k1', 'selfie'),
    'GET',
    '/kyc/admin/applications/k1/images/selfie',
  ],
  ['admin.kycReview', () => admin.reviewKyc('k1', {}), 'POST', '/kyc/admin/applications/k1/review'],
  [
    'admin.kycReverify',
    () => admin.reverifyKyc('k1'),
    'POST',
    '/kyc/admin/applications/k1/reverify',
  ],
  ['admin.accessLog', () => admin.getAccessLog(50), 'GET', '/admin/access-log?limit=50'],
  [
    'admin.revealClaim',
    () => admin.revealClaimContact('c1', 'Customer called us'),
    'GET',
    '/claims/admin/claims/c1/contact',
  ],
  [
    'admin.revealKyc',
    () => admin.revealKycContact('k1', 'Customer called us'),
    'GET',
    '/kyc/admin/applications/k1/contact',
  ],
  ['search.policies', () => search.searchPolicies('health'), 'POST', '/search/policies'],
  ['search.ask', () => search.askPolicy('a-b', 'co-pay?'), 'POST', '/search/ask'],
  ['search.examples', () => search.searchExamples(), 'GET', '/search/examples'],
])('%s', (_name, call, method, path) => {
  it(`calls ${method} ${path}`, async () => {
    await call();
    expect(lastCall()).toEqual([method, path]);
  });
});

describe('special cases', () => {
  it('sends the access reason header when revealing personal data', async () => {
    await admin.revealClaimContact('c1', 'Customer asked for a call back');
    expect(fetchMock.mock.calls[0][1].headers['X-Access-Reason']).toBe(
      'Customer asked for a call back',
    );
  });

  it('escapes user input in paths, so it cannot reach another route', async () => {
    await vehicles.insuranceStatus('../internal/x');
    expect(fetchMock.mock.calls[0][0]).toContain('/vehicles/..%2Finternal%2Fx/insurance-status');
  });

  it('uploads the PDF as multipart form data with the policy type', async () => {
    const file = new File(['%PDF'], 'p.pdf', { type: 'application/pdf' });
    await analyzer.analysePolicy(file, 'motor');
    const body = fetchMock.mock.calls[0][1].body;
    expect(body).toBeInstanceOf(FormData);
    expect(body.get('file')).toBeInstanceOf(File);
    expect(body.get('policy_type')).toBe('motor');
    expect(body.get('keep_original')).toBeNull(); // only sent when the user opts in
    await analyzer.analysePolicy(file, 'auto', { keepOriginal: true });
    expect(fetchMock.mock.calls[1][1].body.get('keep_original')).toBe('true');
  });

  it('sends the payment method as JSON and the Idempotency-Key for orders', async () => {
    await orders.confirmPayment('pi_1', 'card_test_declined');
    expect(fetchMock.mock.calls[0][1].body).toBe('{"payment_method":"card_test_declined"}');
    await orders.createOrder({ product_slug: 'x' }, 'order-key-1');
    expect(fetchMock.mock.calls[1][1].headers['Idempotency-Key']).toBe('order-key-1');
  });
});
