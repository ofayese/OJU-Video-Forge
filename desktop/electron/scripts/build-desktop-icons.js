#!/usr/bin/env node
'use strict';

/**
 * Build the OJU Video Forge icon set from the vector master.
 *
 *   node scripts/build-desktop-icons.js
 *
 * Produces, under desktop/electron/assets/branding/:
 *   - icon-master.svg              (editable vector master, copied verbatim)
 *   - icon-<size>.png              transparent PNGs at every required size
 *   - icon.ico                     multi-resolution Windows icon (PNG-compressed
 *                                  entries at 16/24/32/48/64/128/256)
 * and writes a copy of the .ico to desktop/electron/assets/icon.ico for the
 * BrowserWindow and installer.
 *
 * The ICO is assembled here, byte by byte, from real PNG renders — it is not a
 * renamed PNG. Each directory entry stores a full PNG stream (the format Windows
 * Vista+ accepts), and the file is validated at the end by re-parsing it.
 */

const fs = require('fs');
const path = require('path');
const { Resvg } = require('@resvg/resvg-js');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const BRANDING = path.join(ROOT, 'desktop', 'electron', 'assets', 'branding');
const ASSETS = path.join(ROOT, 'desktop', 'electron', 'assets');
const MASTER = path.join(BRANDING, 'icon-master.svg');

const PNG_SIZES = [1024, 512, 256, 128, 64, 48, 32, 16];
const ICO_SIZES = [16, 24, 32, 48, 64, 128, 256];

function renderPng(svg, size) {
  const resvg = new Resvg(svg, {
    fitTo: { mode: 'width', value: size },
    background: 'rgba(0,0,0,0)',
  });
  return resvg.render().asPng();
}

/**
 * Assemble a multi-resolution ICO from PNG buffers.
 * @param {{size:number, png:Buffer}[]} images
 */
function buildIco(images) {
  const count = images.length;
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0); // reserved
  header.writeUInt16LE(1, 2); // type: icon
  header.writeUInt16LE(count, 4);

  const entries = [];
  const payloads = [];
  let offset = 6 + count * 16;

  for (const { size, png } of images) {
    const entry = Buffer.alloc(16);
    // 0 means 256 in the ICO directory.
    entry.writeUInt8(size >= 256 ? 0 : size, 0); // width
    entry.writeUInt8(size >= 256 ? 0 : size, 1); // height
    entry.writeUInt8(0, 2); // palette count
    entry.writeUInt8(0, 3); // reserved
    entry.writeUInt16LE(1, 4); // color planes
    entry.writeUInt16LE(32, 6); // bits per pixel
    entry.writeUInt32LE(png.length, 8); // bytes in resource
    entry.writeUInt32LE(offset, 12); // offset
    entries.push(entry);
    payloads.push(png);
    offset += png.length;
  }

  return Buffer.concat([header, ...entries, ...payloads]);
}

/** Re-parse an ICO buffer and assert its structure. */
function validateIco(buffer) {
  if (buffer.readUInt16LE(0) !== 0 || buffer.readUInt16LE(2) !== 1) {
    throw new Error('ICO header is invalid');
  }
  const count = buffer.readUInt16LE(4);
  const found = [];
  for (let i = 0; i < count; i += 1) {
    const base = 6 + i * 16;
    const width = buffer.readUInt8(base) || 256;
    const length = buffer.readUInt32LE(base + 8);
    const offset = buffer.readUInt32LE(base + 12);
    if (offset + length > buffer.length) throw new Error(`ICO entry ${i} overruns file`);
    const png = buffer.subarray(offset, offset + length);
    if (png.readUInt32BE(0) !== 0x89504e47) throw new Error(`ICO entry ${i} is not a PNG`);
    found.push(width);
  }
  return found;
}

function main() {
  if (!fs.existsSync(MASTER)) {
    console.error(`Missing vector master: ${MASTER}`);
    process.exit(1);
  }
  const svg = fs.readFileSync(MASTER, 'utf8');

  for (const size of PNG_SIZES) {
    const png = renderPng(svg, size);
    const out = path.join(BRANDING, `icon-${size}.png`);
    fs.writeFileSync(out, png);
    console.log(`png ${size} -> ${path.relative(ROOT, out)} (${png.length} bytes)`);
  }

  const icoImages = ICO_SIZES.map((size) => ({ size, png: renderPng(svg, size) }));
  const ico = buildIco(icoImages);
  const icoOut = path.join(BRANDING, 'icon.ico');
  fs.writeFileSync(icoOut, ico);
  const found = validateIco(ico);
  console.log(`ico -> ${path.relative(ROOT, icoOut)} (${ico.length} bytes) sizes=[${found.join(',')}]`);

  const runtimeIco = path.join(ASSETS, 'icon.ico');
  fs.writeFileSync(runtimeIco, ico);
  console.log(`ico -> ${path.relative(ROOT, runtimeIco)}`);

  // A 1024 master PNG doubles as the renderer/favicon source and About image.
  fs.copyFileSync(path.join(BRANDING, 'icon-256.png'), path.join(ASSETS, 'icon.png'));
}

if (require.main === module) {
  main();
}

module.exports = { buildIco, validateIco, renderPng, PNG_SIZES, ICO_SIZES };
