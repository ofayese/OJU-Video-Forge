'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const { ConfigStore } = require('../src/store');

function tmpPaths() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ovf-store-'));
  return {
    dir,
    configFile: path.join(dir, 'config.json'),
    recentProjectsFile: path.join(dir, 'recent-projects.json'),
    logsDir: path.join(dir, 'logs'),
  };
}

test('ConfigStore starts with defaults when no file exists', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  assert.equal(store.get().mode, 'remote');
});

test('ConfigStore persists and normalizes updates', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  store.update({ mode: 'local', localBaseUrl: 'http://127.0.0.1:9000' });
  const reloaded = new ConfigStore(paths);
  assert.equal(reloaded.get().mode, 'local');
  assert.equal(reloaded.get().localBaseUrl, 'http://127.0.0.1:9000');
});

test('ConfigStore rejects an invalid URL by keeping the default', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  const next = store.update({ remoteBaseUrl: 'http://remote.example.com' });
  assert.equal(next.remoteBaseUrl, 'http://127.0.0.1:8000');
});

test('ConfigStore records recent projects, most-recent-first, de-duplicated, capped', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  store.addRecentProject({ id: 'a', name: 'Alpha' });
  store.addRecentProject({ id: 'b', name: 'Beta' });
  store.addRecentProject({ id: 'a', name: 'Alpha renamed' });
  const recent = store.listRecentProjects();
  assert.equal(recent.length, 2);
  assert.equal(recent[0].id, 'a');
  assert.equal(recent[0].name, 'Alpha renamed');
  assert.equal(recent[1].id, 'b');

  for (let i = 0; i < 20; i += 1) store.addRecentProject({ id: `p${i}`, name: `P${i}` });
  assert.equal(store.listRecentProjects().length, 10);
});

test('ConfigStore ignores malformed recent project entries', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  store.addRecentProject({ id: 123 });
  store.addRecentProject(null);
  assert.equal(store.listRecentProjects().length, 0);
});

test('ConfigStore never stores secrets: config file has only known keys', () => {
  const paths = tmpPaths();
  const store = new ConfigStore(paths);
  store.update({ mode: 'remote', token: 'SHOULD-NOT-PERSIST' });
  const onDisk = JSON.parse(fs.readFileSync(paths.configFile, 'utf8'));
  assert.equal(onDisk.token, undefined);
});
