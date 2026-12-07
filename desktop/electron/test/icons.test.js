'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { buildIco, validateIco, PNG_SIZES, ICO_SIZES } = require('../scripts/build-desktop-icons');

const BRANDING = path.join(__dirname, '..', 'assets', 'branding');

test('buildIco produces a valid multi-resolution icon from PNG buffers', () => {
  // A tiny valid PNG (1x1 transparent) is enough to exercise the container.
  const png1x1 = Buffer.from(
    '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da6360000002000155a2b7b80000000049454e44ae426082',
    'hex',
  );
  const images = [
    { size: 16, png: png1x1 },
    { size: 32, png: png1x1 },
    { size: 256, png: png1x1 },
  ];
  const ico = buildIco(images);
  const found = validateIco(ico);
  assert.deepEqual(found, [16, 32, 256]);
});

test('validateIco rejects a non-ICO buffer', () => {
  assert.throws(() => validateIco(Buffer.from('not an icon')));
});

test('required PNG sizes and ICO sizes are declared', () => {
  for (const size of [1024, 512, 256, 128, 64, 48, 32, 16]) {
    assert.ok(PNG_SIZES.includes(size), `missing PNG size ${size}`);
  }
  for (const size of [16, 32, 48, 256]) {
    assert.ok(ICO_SIZES.includes(size), `missing ICO size ${size}`);
  }
});

test('committed icon.ico is a real multi-resolution icon with the required sizes', () => {
  const icoPath = path.join(BRANDING, 'icon.ico');
  assert.ok(fs.existsSync(icoPath), 'icon.ico must be committed');
  const buffer = fs.readFileSync(icoPath);
  const found = validateIco(buffer);
  for (const size of [16, 32, 48, 256]) {
    assert.ok(found.includes(size), `icon.ico missing ${size}px`);
  }
});

test('committed PNG variants exist at every required size', () => {
  for (const size of PNG_SIZES) {
    const pngPath = path.join(BRANDING, `icon-${size}.png`);
    assert.ok(fs.existsSync(pngPath), `missing icon-${size}.png`);
    const buffer = fs.readFileSync(pngPath);
    // PNG signature
    assert.equal(buffer.subarray(0, 8).toString('hex'), '89504e470d0a1a0a');
  }
});
