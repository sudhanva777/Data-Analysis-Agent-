import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';

// Starts in a clean browser context. Invalid submissions must stop in React.
export async function checkPublicForms(page, base) {
  let attempts = 0;
  const countAttempts = request => {
    if (request.method() === 'POST') attempts++;
  };
  page.on('request', countAttempts);
  const submit = () => page.locator('button[type=submit]').click();
  const expectError = text => page.getByText(text, { exact: true }).first().waitFor();

  await page.goto(base + '/dashboard');
  await page.waitForURL('**/login');
  await submit();
  await expectError('Email is required');
  await expectError('Password is required');
  await page.fill('#email', 'invalid');
  await submit();
  await expectError('Enter a valid email address');
  await page.goto(base + '/settings');
  await page.waitForURL('**/login');
  await page.goto(base + '/');
  await page.locator('a[href="/register"]').first().click();
  await page.waitForURL('**/register');
  await submit();
  await expectError('Name is required');
  await page.fill('#name', 'Test Member');
  await page.fill('#email', 'invalid');
  await submit();
  await expectError('Enter a valid email address');
  await page.fill('#email', randomUUID() + '@example.com');
  await page.fill('#password', randomUUID());
  await page.fill('#confirmPassword', randomUUID());
  await submit();
  await expectError('Passwords do not match');
  await page.fill('#password', 'short');
  await submit();
  await expectError('Password must be at least 8 characters');
  await page.fill('#password', 'é'.repeat(37));
  await submit();
  await expectError('Password must not exceed 72 bytes');
  const valid = randomUUID();
  await page.fill('#password', valid);
  await page.fill('#confirmPassword', valid);
  await submit();
  await page.getByText(/Please accept the Terms of Service/).first().waitFor();
  assert.equal(attempts, 0);
  page.off('request', countAttempts);
  console.log('Public routes, login and registration validation passed.');
}

// Call only at the end of a disposable run. Intentionally fills the local
// one-minute windows using invalid payloads so no accounts are persisted.
export async function checkRateLimit(page, base) {
  if (process.env.QA_TEST_DB !== '1' || new URL(base).hostname !== '127.0.0.1') {
    throw new Error('Use the isolated local test setup for rate checks.');
  }
  for (const [route, limit] of [['register', 15], ['login', 30]]) {
    await page.goto(base + '/' + route);
    const [status, delay] = await page.evaluate(async ([route, limit]) => {
      for (let i = 0; i <= limit; i++) {
        const response = await fetch('/api/auth/' + route, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Session-Mode': 'cookie' },
          body: '{}',
        });
        if (response.status !== 422) {
          return [response.status, Number(response.headers.get('Retry-After'))];
        }
      }
      return [422, 0];
    }, [route, limit]);
    assert.equal(status, 429);
    assert.ok(delay > 0 && delay <= 60);
  }
  await page.fill('#email', randomUUID() + '@example.com');
  await page.fill('#password', randomUUID());
  await page.locator('button[type=submit]').click();
  await page.getByText(/Too many attempts. Try again in \d+ seconds/).first().waitFor();
  console.log('Browser throttling and retry instructions passed.');
}
