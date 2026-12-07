'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const { probeBackend, probeAuthSurface, describeNetworkError, joinUrl } = require('../src/backend');

function jsonResponse(body, { status = 200 } = {}) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

test('joinUrl normalizes slashes', () => {
  assert.equal(joinUrl('https://h/', '/health/live'), 'https://h/health/live');
  assert.equal(joinUrl('https://h', '/health/live'), 'https://h/health/live');
});

test('probeBackend reports reachable/ready/identity on a healthy backend', async () => {
  const fetchImpl = async (url) => {
    if (url.endsWith('/health/live')) return jsonResponse({ ok: true });
    if (url.endsWith('/health/ready')) return jsonResponse({ ready: true });
    if (url.endsWith('/openapi.json')) return jsonResponse({ info: { title: 'OJU Video Forge', version: '0.1.0' } });
    return new Response('nope', { status: 404 });
  };
  const report = await probeBackend('https://api.example.com', { fetchImpl });
  assert.equal(report.reachable, true);
  assert.equal(report.live, true);
  assert.equal(report.ready, true);
  assert.equal(report.https, true);
  assert.equal(report.identity.version, '0.1.0');
});

test('probeBackend treats a 503 readiness body as reachable-but-not-ready', async () => {
  const fetchImpl = async (url) => {
    if (url.endsWith('/health/live')) return jsonResponse({ ok: true });
    if (url.endsWith('/health/ready')) return jsonResponse({ ready: false }, { status: 503 });
    if (url.endsWith('/openapi.json')) return jsonResponse({ info: { version: '0.1.0' } });
    return new Response('', { status: 404 });
  };
  const report = await probeBackend('http://127.0.0.1:8000', { fetchImpl });
  assert.equal(report.reachable, true);
  assert.equal(report.ready, false);
});

test('probeBackend reports unreachable with a diagnostic', async () => {
  const fetchImpl = async () => {
    const error = new Error('connect ECONNREFUSED 127.0.0.1:8000');
    error.code = 'ECONNREFUSED';
    throw error;
  };
  const report = await probeBackend('http://127.0.0.1:8000', { fetchImpl });
  assert.equal(report.reachable, false);
  assert.match(report.error, /refused/i);
});

test('probeAuthSurface detects 401 as an available auth surface', async () => {
  const fetchImpl = async () => new Response('', { status: 401 });
  const result = await probeAuthSurface('https://api.example.com', { fetchImpl });
  assert.equal(result.available, true);
});

test('probeAuthSurface flags 404 as no auth endpoint', async () => {
  const fetchImpl = async () => new Response('', { status: 404 });
  const result = await probeAuthSurface('https://api.example.com', { fetchImpl });
  assert.equal(result.available, false);
});

test('describeNetworkError maps TLS and DNS codes', () => {
  assert.match(describeNetworkError({ code: 'CERT_HAS_EXPIRED' }), /expired/i);
  assert.match(describeNetworkError({ code: 'SELF_SIGNED_CERT_IN_CHAIN' }), /verified/i);
  assert.match(describeNetworkError({ code: 'ENOTFOUND' }), /resolved/i);
});

test('probeBackend does not throw when openapi.json is missing', async () => {
  const fetchImpl = async (url) => {
    if (url.endsWith('/health/live')) return jsonResponse({ ok: true });
    return new Response('', { status: 404 });
  };
  const report = await probeBackend('http://127.0.0.1:8000', { fetchImpl });
  assert.equal(report.reachable, true);
  assert.equal(report.identity, null);
});
