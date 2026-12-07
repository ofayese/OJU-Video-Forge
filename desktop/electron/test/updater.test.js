'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { validateUpdateFeedUrl, evaluateUpdatePolicy } = require('../src/updater');
const { sign: signHook, signingConfigured } = require('../scripts/sign-if-configured');

const PKG = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'));

test('update feed validation accepts only clean HTTPS origins', () => {
  assert.equal(validateUpdateFeedUrl('https://updates.example.com/').ok, true);
  assert.equal(validateUpdateFeedUrl('http://updates.example.com/').ok, false);
  assert.equal(validateUpdateFeedUrl('ftp://updates.example.com/').ok, false);
  assert.equal(validateUpdateFeedUrl('https://user:pass@updates.example.com/').ok, false);
  assert.equal(validateUpdateFeedUrl('').ok, false);
  assert.equal(validateUpdateFeedUrl(undefined).ok, false);
});

test('insecure update feeds are allowed only with an explicit development flag', () => {
  assert.equal(validateUpdateFeedUrl('http://127.0.0.1:8080/', { allowInsecureHttp: true }).ok, true);
  assert.equal(validateUpdateFeedUrl('http://updates.example.com/', { allowInsecureHttp: true }).ok, true);
});

test('update policy is disabled without signing, regardless of feed', () => {
  const policy = evaluateUpdatePolicy({ feedUrl: 'https://updates.example.com/', signingConfigured: false });
  assert.equal(policy.enabled, false);
  assert.equal(policy.state, 'disabled');
  assert.match(policy.reason, /signing/i);
});

test('update policy is disabled without a feed, even if signed', () => {
  const policy = evaluateUpdatePolicy({ feedUrl: '', signingConfigured: true });
  assert.equal(policy.enabled, false);
  assert.equal(policy.state, 'disabled');
});

test('update policy enables only with signing and a valid HTTPS feed', () => {
  const policy = evaluateUpdatePolicy({ feedUrl: 'https://updates.example.com/', signingConfigured: true });
  assert.equal(policy.enabled, true);
  assert.equal(policy.state, 'available');
  assert.equal(policy.url, 'https://updates.example.com');
});

test('the production publish channel is intentionally not configured', () => {
  // Guard against accidentally enabling a public release channel before
  // signing infrastructure exists (Milestone 4: updates stay disabled).
  assert.equal(PKG.build.publish === null || PKG.build.publish === undefined, true);
});

test('the signing hook is a no-op without certificate configuration', () => {
  const keys = ['OVF_SIGNING_PFX_PATH', 'OVF_SIGNING_PFX_PASSWORD', 'OVF_SIGNING_CERT_THUMBPRINT'];
  const original = Object.fromEntries(keys.map((key) => [key, process.env[key]]));
  try {
    for (const key of keys) delete process.env[key];
    assert.equal(signingConfigured(process.env), false);
    // Must not throw and must not attempt any signing tool invocation.
    assert.doesNotThrow(() => signHook('C:\\nonexistent\\app.exe', null, 'x64', {}));
  } finally {
    for (const key of keys) {
      if (original[key] === undefined) delete process.env[key];
      else process.env[key] = original[key];
    }
  }
});

test('signing hook reports configured when a PFX or thumbprint is present', () => {
  assert.equal(signingConfigured({ OVF_SIGNING_PFX_PATH: 'cert.pfx', OVF_SIGNING_PFX_PASSWORD: 'x' }), true);
  assert.equal(signingConfigured({ OVF_SIGNING_CERT_THUMBPRINT: 'abc' }), true);
  assert.equal(signingConfigured({ OVF_SIGNING_PFX_PATH: 'cert.pfx' }), false);
  assert.equal(signingConfigured({ OVF_SIGNING_PFX_PASSWORD: 'x' }), false);
});

test('builder win config wires the signing hook with a display publisher only', () => {
  assert.equal(PKG.build.win.signtoolOptions.sign, 'scripts/sign-if-configured.js');
  // publisherName is a display string, not evidence of a signature.
  assert.equal(PKG.build.win.signtoolOptions.publisherName, 'OJU Video Forge');
});
