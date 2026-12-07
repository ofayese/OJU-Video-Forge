'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const {
  APP_ORIGIN,
  buildContentSecurityPolicy,
  isInternalNavigation,
  isSafeExternalUrl,
  IPC_CHANNELS,
  isAllowedInvokeChannel,
} = require('../src/security');

test('APP_ORIGIN is the ovf://app origin', () => {
  assert.equal(APP_ORIGIN, 'ovf://app');
});

test('CSP forbids inline scripts and object embeds, scopes connect-src', () => {
  const csp = buildContentSecurityPolicy('');
  assert.match(csp, /default-src 'self'/);
  assert.match(csp, /script-src 'self'/);
  assert.match(csp, /object-src 'none'/);
  assert.match(csp, /frame-ancestors 'none'/);
  assert.match(csp, /connect-src 'self'/);
  assert.doesNotMatch(csp, /unsafe-eval/);
  assert.doesNotMatch(csp, /script-src[^;]*unsafe-inline/);
});

test('CSP adds the backend origin to connect-src when provided', () => {
  const csp = buildContentSecurityPolicy('https://api.example.com');
  assert.match(csp, /connect-src 'self' https:\/\/api\.example\.com/);
});

test('isInternalNavigation allows only the app origin', () => {
  assert.equal(isInternalNavigation('ovf://app/index.html'), true);
  assert.equal(isInternalNavigation('ovf://app/projects/123'), true);
  assert.equal(isInternalNavigation('https://evil.example.com'), false);
  assert.equal(isInternalNavigation('file:///etc/passwd'), false);
  assert.equal(isInternalNavigation('javascript:alert(1)'), false);
});

test('isSafeExternalUrl allows only http(s)', () => {
  assert.equal(isSafeExternalUrl('https://example.com'), true);
  assert.equal(isSafeExternalUrl('http://example.com'), true);
  assert.equal(isSafeExternalUrl('file:///c:/secret'), false);
  assert.equal(isSafeExternalUrl('javascript:alert(1)'), false);
  assert.equal(isSafeExternalUrl('not a url'), false);
});

test('only allowlisted channels are accepted', () => {
  assert.equal(isAllowedInvokeChannel(IPC_CHANNELS.APP_INFO), true);
  assert.equal(isAllowedInvokeChannel(IPC_CHANNELS.BACKEND_STATUS), true);
  assert.equal(isAllowedInvokeChannel('ovf:evil'), false);
  assert.equal(isAllowedInvokeChannel('some:random'), false);
});
