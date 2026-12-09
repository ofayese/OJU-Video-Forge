#!/usr/bin/env node
'use strict';

/**
 * Generate the Windows release manifest, checksums, and a CycloneDX-style SBOM
 * for the desktop installer. Read-only over the built artifacts; writes only
 * into the given output directory.
 *
 * Usage: node scripts/generate-release-manifest.js --release release-m6 --out release-m6
 */

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i !== -1 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}

const ROOT = path.resolve(__dirname, '..');
const RELEASE_DIR = path.resolve(ROOT, arg('release', 'release-m6'));
const OUT_DIR = path.resolve(ROOT, arg('out', arg('release', 'release-m6')));

function sha256(file) {
  const hash = crypto.createHash('sha256');
  hash.update(fs.readFileSync(file));
  return hash.digest('hex');
}

function findInstaller() {
  const entries = fs.readdirSync(RELEASE_DIR).filter((f) => f.endsWith('.exe'));
  if (entries.length !== 1) {
    throw new Error(`expected exactly one installer .exe in ${RELEASE_DIR}, found ${entries.length}`);
  }
  return path.join(RELEASE_DIR, entries[0]);
}

function readPkg() {
  return JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
}

function packageInventory() {
  const lock = JSON.parse(fs.readFileSync(path.join(ROOT, 'package-lock.json'), 'utf8'));
  const components = [];
  for (const [key, value] of Object.entries(lock.packages || {})) {
    if (!key) continue; // the root package
    const name = value.name || key.split('node_modules/').pop();
    if (!name || !value.version) continue;
    components.push({ name, version: value.version, dev: Boolean(value.dev) });
  }
  return components.sort((a, b) => a.name.localeCompare(b.name));
}

function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const pkg = readPkg();
  const installer = findInstaller();
  const installerSha = sha256(installer);
  const installerSize = fs.statSync(installer).size;

  // CycloneDX-style SBOM of the packaged dependency set (informational; not a
  // substitute for a signed SBOM produced by a hardened pipeline).
  const components = packageInventory();
  const sbom = {
    bomFormat: 'CycloneDX',
    specVersion: '1.5',
    metadata: {
      component: {
        type: 'application',
        name: pkg.name,
        version: pkg.version,
        purl: `pkg:npm/${pkg.name}@${pkg.version}`,
      },
      properties: [
        { name: 'oju:platform', value: 'win32-x64' },
        { name: 'oju:electron', value: pkg.devDependencies.electron },
        { name: 'oju:electron-builder', value: pkg.devDependencies['electron-builder'] },
      ],
    },
    components: components.map((c) => ({
      type: 'library',
      name: c.name,
      version: c.version,
      purl: `pkg:npm/${c.name.replace(/^@/, '%40')}@${c.version}`,
      scope: c.dev ? 'optional' : 'required',
    })),
  };
  fs.writeFileSync(path.join(OUT_DIR, 'sbom.cdx.json'), `${JSON.stringify(sbom, null, 2)}\n`);

  const manifest = {
    product: 'OJU Video Forge',
    platform: 'win32-x64',
    applicationVersion: pkg.version,
    electron: pkg.devDependencies.electron,
    electronBuilder: pkg.devDependencies['electron-builder'],
    installer: {
      filename: path.basename(installer),
      bytes: installerSize,
      sha256: installerSha,
    },
    signing: {
      status: 'UNSIGNED',
      classification: 'UNSIGNED_DEVELOPMENT_RELEASE_CANDIDATE',
      note: 'No Authenticode signature. publisherName in package.json is a display string only.',
    },
    updates: {
      status: 'DISABLED',
      reason: 'No signing certificate and no update feed; automatic updates are disabled by policy.',
    },
    generatedBy: 'scripts/generate-release-manifest.js',
  };
  fs.writeFileSync(path.join(OUT_DIR, 'release-manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
  fs.writeFileSync(path.join(OUT_DIR, 'SHA256SUMS.txt'), `${installerSha}  ${path.basename(installer)}\n`);

  console.log(JSON.stringify(manifest, null, 2));
}

main();
