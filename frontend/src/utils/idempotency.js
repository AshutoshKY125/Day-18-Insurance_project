/**
 * A fresh Idempotency-Key for one logical write (e.g. "buy this policy").
 * crypto.randomUUID is built into every modern browser and is cryptographically random,
 * so two customers can never collide.
 */
export function newIdempotencyKey(prefix = 'web') {
  return `${prefix}-${crypto.randomUUID()}`;
}
