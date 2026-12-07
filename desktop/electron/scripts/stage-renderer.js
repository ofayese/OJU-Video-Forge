#!/usr/bin/env node
'use strict';

/**
 * Stage the built frontend into the desktop app for packaging.
 *
 * Copies frontend/dist -> desktop/electron/renderer so that, once packaged, the
 * renderer is served from app.getAppPath()/renderer over the ovf://app scheme.
 * Fails if the frontend has not been built.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const SRC = path.join(ROOT, 'frontend', 'dist');
const DEST = path.join(ROOT, 'desktop', 'electron', 'renderer');

function main() {
  if (!fs.existsSync(path.join(SRC, 'index.html'))) {
    console.error(`Frontend build not found at ${SRC}. Run "npm run build" in frontend/ first.`);
    process.exit(1);
  }
  fs.rmSync(DEST, { recursive: true, force: true });
  fs.cpSync(SRC, DEST, { recursive: true });
  console.log(`Staged renderer: ${path.relative(ROOT, SRC)} -> ${path.relative(ROOT, DEST)}`);
}

main();
