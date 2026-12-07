'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const {
  DEFAULT_CONFIG,
  isLoopbackHost,
  validateBackendUrl,
  normalizeConfig,
  activeBaseUrl,
  checkVersionCompatibility,
} = require('../src/config');

test('isLoopbackHost recognizes loopback forms only', () => {
  assert.equal(isLoopbackHost('localhost'), true);
  assert.equal(isLoopbackHost('127.0.0.1'), true);
  assert.equal(isLoopbackHost('::1'), true);
  assert.equal(isLoopbackHost('[::1]'), true);
  assert.equal(isLoopbackHost('example.com'), false);
  assert.equal(isLoopbackHost(''), false);
});

test('validateBackendUrl accepts https origins', () => {
  const result = validateBackendUrl('https://video-api.example.com');
  assert.equal(result.ok, true);
  assert.equal(result.url, 'https://video-api.example.com');
});

test('validateBackendUrl accepts http for loopback', () => {
  const result = validateBackendUrl('http://127.0.0.1:8000');
  assert.equal(result.ok, true);
  assert.equal(result.url, 'http://127.0.0.1:8000');
});

test('validateBackendUrl rejects plaintext http for remote hosts by default', () => {
  const result = validateBackendUrl('http://video-api.example.com');
  assert.equal(result.ok, false);
  assert.match(result.reason, /https/i);
});

test('validateBackendUrl allows insecure http when explicitly enabled', () => {
  const result = validateBackendUrl('http://video-api.example.com', { allowInsecureHttp: true });
  assert.equal(result.ok, true);
});

test('validateBackendUrl rejects credentials, paths, and queries', () => {
  assert.equal(validateBackendUrl('https://user:pass@host').ok, false);
  assert.equal(validateBackendUrl('https://host/api').ok, false);
  assert.equal(validateBackendUrl('https://host?x=1').ok, false);
  assert.equal(validateBackendUrl('ftp://host').ok, false);
  assert.equal(validateBackendUrl('not a url').ok, false);
  assert.equal(validateBackendUrl('').ok, false);
});

test('normalizeConfig fills defaults and clamps invalid mode', () => {
  const config = normalizeConfig({ mode: 'bogus' });
  assert.equal(config.mode, DEFAULT_CONFIG.mode);
  assert.equal(config.remoteBaseUrl, DEFAULT_CONFIG.remoteBaseUrl);
  assert.equal(config.allowInsecureHttp, false);
});

test('normalizeConfig strips trailing path on urls', () => {
  const config = normalizeConfig({ remoteBaseUrl: 'https://host.example.com/' });
  assert.equal(config.remoteBaseUrl, 'https://host.example.com');
});

test('activeBaseUrl switches on mode', () => {
  const config = normalizeConfig({ mode: 'local', localBaseUrl: 'http://127.0.0.1:9000' });
  assert.equal(activeBaseUrl(config), 'http://127.0.0.1:9000');
  const remote = normalizeConfig({ mode: 'remote', remoteBaseUrl: 'https://api.example.com' });
  assert.equal(activeBaseUrl(remote), 'https://api.example.com');
});

test('checkVersionCompatibility compares majors', () => {
  assert.equal(checkVersionCompatibility(0, '0.1.0').status, 'compatible');
  assert.equal(checkVersionCompatibility(0, '1.0.0').status, 'incompatible');
  assert.equal(checkVersionCompatibility(0, '').status, 'warning');
  assert.equal(checkVersionCompatibility(0, 'garbage').status, 'warning');
});
