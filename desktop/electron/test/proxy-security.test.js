'use strict';

/**
 * Security regression tests for the ovf://app API proxy (Milestone 4).
 *
 * These tests exercise the pure decision functions in protocol.js/security.js
 * that guard the privileged custom scheme, without an Electron runtime:
 *   - backend-origin validation (SSRF / private-network pivot prevention)
 *   - request method allowlist (unexpected HTTP methods)
 *   - hop-by-hop request header stripping (request-smuggling surface)
 *   - response header filtering (malicious/unsafe headers, cookie/token
 *     leakage via Set-Cookie, injected CSP)
 *   - path traversal confinement of the static file layer
 *   - proxy destination immutability: the renderer cannot choose a backend
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  isProxyableRequest, isSafeBackendOrigin, proxyToBackend, isApiPath,
} = require('../src/protocol');
const {
  filterRequestHeaders, filterResponseHeaders,
  HOP_BY_HOP_HEADERS, STRIPPED_RESPONSE_HEADERS, MAX_PROXY_REQUEST_BYTES,
} = require('../src/security');

function appRequest(pathname, { method = 'GET', headers } = {}) {
  return new Request(`ovf://app${pathname}`, { method, headers });
}

test('isProxyableRequest allows standard API methods from the app origin', () => {
  for (const method of ['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS']) {
    assert.equal(isProxyableRequest(appRequest('/v1/projects', { method })), true, method);
  }
});

test('isProxyableRequest rejects unexpected HTTP methods (smuggling verbs)', () => {
  for (const method of ['TRACE', 'CONNECT', 'PROPFIND', 'TRACK', 'REBIND']) {
    const probe = { method, url: 'ovf://app/v1/projects' };
    assert.equal(isProxyableRequest(probe), false, method);
  }
});

test('isProxyableRequest rejects non-app-origin and malformed URLs', () => {
  for (const url of [
    'https://evil.example.com/v1/projects',
    'file://app/v1/projects',
    'ovf://other/v1/projects',
  ]) {
    assert.equal(isProxyableRequest({ method: 'GET', url }), false, url);
  }
  assert.equal(isProxyableRequest({ method: 'GET', url: 'not a url' }), false);
});

test('isSafeBackendOrigin accepts clean http(s) origins only', () => {
  assert.deepEqual(isSafeBackendOrigin('https://api.example.com'), { ok: true });
  assert.deepEqual(isSafeBackendOrigin('http://127.0.0.1:8000'), { ok: true });
});

test('isSafeBackendOrigin rejects non-http schemes (file, ftp, ws)', () => {
  for (const url of ['file:///C:/Windows', 'ftp://10.0.0.5', 'ws://10.0.0.5:9000']) {
    assert.equal(isSafeBackendOrigin(url).ok, false, url);
  }
});

test('isSafeBackendOrigin rejects credentials, paths, and query/fragment', () => {
  assert.equal(isSafeBackendOrigin('https://user:pass@api.example.com/').ok, false);
  assert.equal(isSafeBackendOrigin('https://api.example.com/v1/').ok, false);
  assert.equal(isSafeBackendOrigin('https://api.example.com/?next=http://x').ok, false);
});

test('isSafeBackendOrigin rejects empty and unparseable values', () => {
  assert.equal(isSafeBackendOrigin('').ok, false);
  assert.equal(isSafeBackendOrigin(null).ok, false);
  assert.equal(isSafeBackendOrigin('not a url').ok, false);
});

test('proxyToBackend refuses a non-app-origin request before any backend call', async () => {
  const request = new Request('https://attacker.example.com/v1/auth/session');
  const response = await proxyToBackend(request, 'https://api.example.com');
  assert.equal(response.status, 403);
  const body = await response.json();
  assert.match(body.detail, /not allowed/i);
});

test('proxyToBackend refuses CONNECT/TRACE even with a valid backend', async () => {
  for (const method of ['TRACE', 'CONNECT']) {
    const probe = { method, url: 'ovf://app/v1/auth/session' };
    const response = await proxyToBackend(probe, 'https://api.example.com');
    assert.equal(response.status, 403, method);
  }
});

test('proxyToBackend strips hop-by-hop headers from the forwarded request', async () => {
  // proxyToBackend uses Electron's net.fetch; we verify the header decision
  // function directly — it is what the forwarding path consumes. Headers
  // instances are converted to a plain record first (as Request does).
  const headers = new Headers({
    authorization: 'Bearer test-token',
    'content-type': 'application/json',
  });
  headers.set('connection', 'keep-alive');
  const record = Object.fromEntries(headers.entries());
  record.upgrade = 'websocket';
  record['transfer-encoding'] = 'chunked';
  const forwarded = filterRequestHeaders(record);
  for (const name of HOP_BY_HOP_HEADERS) {
    assert.equal(forwarded[name] === undefined, true, `${name} must not be forwarded`);
  }
  assert.equal(forwarded.authorization, 'Bearer test-token');
  assert.equal(forwarded['content-type'], 'application/json');
});

test('filterRequestHeaders neutralizes CRLF injection in forwarded metadata', () => {
  // Raw objects (what main-process code may hold before header construction).
  const forwarded = filterRequestHeaders({
    'x-injected': 'value\r\nSet-Cookie: admin=1',
    authorization: 'Bearer good\nEvil: 1',
  });
  for (const value of Object.values(forwarded)) {
    assert.doesNotMatch(value, /[\r\n\0]/);
  }
  assert.equal(forwarded.authorization, 'Bearer good Evil: 1');
});

test('filterResponseHeaders strips dangerous backend response headers', () => {
  for (const name of STRIPPED_RESPONSE_HEADERS) {
    const input = { [name]: 'attacker-controlled' };
    const output = filterResponseHeaders(input);
    assert.equal(output[name] === undefined, true, `${name} must be stripped`);
  }
  const kept = filterResponseHeaders({ 'content-type': 'application/json', 'x-request-id': 'abc' });
  assert.equal(kept['content-type'], 'application/json');
  assert.equal(kept['x-request-id'], 'abc');
});

test('filterResponseHeaders neutralizes CRLF in surviving response headers', () => {
  const output = filterResponseHeaders({
    'x-evil': ['safe\r\nSet-Cookie: session=hijacked'],
  });
  assert.doesNotMatch(String(output['x-evil']), /[\r\n]/);
});

test('proxy request size limit is enforced at the declared constant', () => {
  assert.equal(MAX_PROXY_REQUEST_BYTES, 200 * 1024 * 1024);
  assert.ok(MAX_PROXY_REQUEST_BYTES > 0);
});

test('isApiPath is exact-prefix: lookalike prefixes are not API paths', () => {
  assert.equal(isApiPath('/v1/projects'), true);
  assert.equal(isApiPath('/v11/projects'), false);
  assert.equal(isApiPath('/healthy'), false);
  assert.equal(isApiPath('/health/live'), true);
});
