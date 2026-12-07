'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');

const { resolveRequestPath, isApiPath, contentTypeFor } = require('../src/protocol');

const ROOT = path.join('C:', 'app', 'renderer');

test('isApiPath matches /v1 and /health prefixes', () => {
  assert.equal(isApiPath('/v1/projects'), true);
  assert.equal(isApiPath('/v1'), true);
  assert.equal(isApiPath('/health/live'), true);
  assert.equal(isApiPath('/health'), true);
  assert.equal(isApiPath('/assets/index.js'), false);
  assert.equal(isApiPath('/'), false);
});

test('resolveRequestPath maps / to index.html', () => {
  const resolved = resolveRequestPath(ROOT, 'ovf://app/');
  assert.equal(resolved, path.join(ROOT, 'index.html'));
});

test('resolveRequestPath resolves asset files inside root', () => {
  const resolved = resolveRequestPath(ROOT, 'ovf://app/assets/index-abc.js');
  assert.equal(resolved, path.join(ROOT, 'assets', 'index-abc.js'));
});

test('resolveRequestPath falls back to index.html for extensionless SPA routes', () => {
  const resolved = resolveRequestPath(ROOT, 'ovf://app/projects/123');
  assert.equal(resolved, path.join(ROOT, 'index.html'));
});

test('resolveRequestPath never escapes root', () => {
  const root = path.resolve(ROOT);
  // The URL parser normalizes traversal segments (literal and percent-encoded)
  // before we resolve, so the invariant to assert is confinement, not null.
  for (const url of [
    'ovf://app/../../secret.txt',
    'ovf://app/%2e%2e/%2e%2e/secret.txt',
    'ovf://app/assets/../../../etc/passwd',
  ]) {
    const resolved = resolveRequestPath(ROOT, url);
    if (resolved === null) continue; // rejected outright: also safe
    const relative = path.relative(root, path.resolve(resolved));
    assert.ok(!relative.startsWith('..') && !path.isAbsolute(relative), `escaped root: ${resolved}`);
  }
});

test('resolveRequestPath rejects foreign origins', () => {
  assert.equal(resolveRequestPath(ROOT, 'https://evil.example.com/index.html'), null);
  assert.equal(resolveRequestPath(ROOT, 'file:///c:/windows/win.ini'), null);
});

test('contentTypeFor maps known extensions', () => {
  assert.equal(contentTypeFor('a.js'), 'text/javascript');
  assert.equal(contentTypeFor('a.css'), 'text/css');
  assert.equal(contentTypeFor('a.png'), 'image/png');
  assert.equal(contentTypeFor('a.unknown'), 'application/octet-stream');
});
