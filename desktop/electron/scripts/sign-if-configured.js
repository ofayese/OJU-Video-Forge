'use strict';

/**
 * Signing-ready Authenticode hook for electron-builder (Milestone 4).
 *
 * electron-builder invokes this custom "sign" hook for the Electron
 * executable (and DLLs) when `win.sign` is configured. The hook is a no-op
 * unless a real certificate is configured through one of:
 *
 *   - env OVF_SIGNING_PFX_PATH  + OVF_SIGNING_PFX_PASSWORD  (PFX/PKCS#12)
 *   - env OVF_SIGNING_CERT_THUMBPRINT                    (certificate store)
 *
 * If neither is present, the hook returns without signing and the build
 * produces an UNSIGNED development installer. This is deliberate: an
 * unsigned build must never be presented as a signed production release,
 * and no private key material may ever be stored in the repository or
 * exposed to untrusted pull-request workflows (CI reads it from an
 * environment-scoped secret only).
 *
 * Timestamping uses the configured RFC 3161 server so signatures remain
 * valid after the certificate expires.
 */

const { spawnSync } = require('child_process');

const DEFAULT_TIMESTAMP_SERVER = 'http://timestamp.digicert.com';

/** Returns true if signing is possible in this environment. */
function signingConfigured(env = process.env) {
  return Boolean(
    (env.OVF_SIGNING_PFX_PATH && env.OVF_SIGNING_PFX_PASSWORD)
    || env.OVF_SIGNING_CERT_THUMBPRINT,
  );
}

function signWithSigntool(targetPath, env) {
  if (typeof targetPath !== 'string' || !targetPath) {
    throw new Error(`Invalid sign target: expected file path string, got ${typeof targetPath}`);
  }
  const timestampServer = env.OVF_SIGNING_TIMESTAMP_URL || DEFAULT_TIMESTAMP_SERVER;
  const args = [
    'sign',
    '/fd', 'SHA256',
    '/tr', timestampServer,
    '/td', 'SHA256',
  ];
  if (env.OVF_SIGNING_PFX_PATH) {
    args.push('/f', env.OVF_SIGNING_PFX_PATH, '/p', env.OVF_SIGNING_PFX_PASSWORD);
  } else {
    args.push('/sha1', env.OVF_SIGNING_CERT_THUMBPRINT);
  }
  if (env.OVF_SIGNING_DESCRIPTION) {
    args.push('/d', env.OVF_SIGNING_DESCRIPTION);
  }
  args.push(targetPath);
  const result = spawnSync('signtool', args, { stdio: 'inherit' });
  if (result.error || result.status !== 0) {
    throw new Error(`signtool failed (exit ${result.status ?? 'unknown'}) for ${targetPath}`);
  }
}

/** electron-builder custom sign hook. */
function sign(configuration, _target, _arch, _options) {
  const env = process.env;
  if (!signingConfigured(env)) {
    // Owner decision required: no certificate is provisioned. Leave the
    // artifact unsigned and say so; never fabricate a signature.
    console.warn('[sign] No signing certificate configured '
      + '(OVF_SIGNING_PFX_PATH or OVF_SIGNING_CERT_THUMBPRINT). '
      + `Leaving unsigned: ${typeof configuration === 'string' ? configuration : 'signable artifact'}`);
    return;
  }
  const targetPath = configuration?.path ?? (typeof configuration === 'string' ? configuration : undefined);
  signWithSigntool(targetPath, env);
}

module.exports = { sign, signingConfigured, DEFAULT_TIMESTAMP_SERVER };
