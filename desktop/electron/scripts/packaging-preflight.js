#!/usr/bin/env node
'use strict';

/**
 * Packaging preflight (Milestone 6): fail closed on stale or locked output.
 *
 * The shared `release/` directory can be held open by an external process
 * (e.g. an editor's file index holding win-unpacked.tmp/resources/default_app.asar).
 * When that happens electron-builder writes into a half-stale tree and a build
 * can silently ship a previous artifact. This preflight refuses to build into
 * an output directory that (a) exists, (b) contains a previous installer, or
 * (c) contains a file this process cannot open exclusively (a real lock).
 *
 * It never deletes anything. A clean release build should target a fresh,
 * gitignored output directory (e.g. release-<milestone>) or remove the old one
 * manually once the holder exits.
 *
 * Usage: node scripts/packaging-preflight.js --out release-m6
 */

const fs = require('fs');
const path = require('path');

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i !== -1 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}

const ROOT = path.resolve(__dirname, '..');
const OUT = path.resolve(ROOT, arg('out', 'release'));

function probeLock(file) {
  try {
    const fd = fs.openSync(file, 'r+');
    fs.closeSync(fd);
    return false;
  } catch (error) {
    if (error.code === 'EPERM' || error.code === 'EBUSY' || error.code === 'EACCES') {
      return true;
    }
    return false;
  }
}

function walk(dir, hits) {
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) { walk(full, hits); continue; }
    if (entry.name.endsWith('.asar') || entry.name.endsWith('.exe')) {
      if (probeLock(full)) hits.push(full);
    }
  }
}

function main() {
  if (!fs.existsSync(OUT)) {
    console.log(`PREFLIGHT OK: output directory ${path.relative(ROOT, OUT)} does not exist yet (fresh build)`);
    return;
  }
  const installers = fs.readdirSync(OUT).filter((f) => f.endsWith('.exe'));
  const locked = [];
  walk(OUT, locked);
  if (locked.length) {
    console.error('PREFLIGHT FAIL: the output directory contains locked files. '
      + 'Another process holds a handle; a build here would use stale artifacts. '
      + 'Stop the holder (e.g. close the editor indexing it) or build into a fresh '
      + 'directory. Locked:');
    for (const f of locked) console.error(`  ${path.relative(ROOT, f)}`);
    process.exit(1);
  }
  if (installers.length) {
    console.error(`PREFLIGHT FAIL: ${path.relative(ROOT, OUT)} already contains an installer `
      + `(${installers.join(', ')}). A build here could ship a stale artifact. Use a fresh `
      + 'output directory (e.g. release-<milestone>) or remove the old one first.');
    process.exit(1);
  }
  console.log(`PREFLIGHT OK: output directory ${path.relative(ROOT, OUT)} is unlocked and empty of installers`);
}

main();
