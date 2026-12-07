'use strict';

/**
 * Desktop configuration: defaults, validation, normalization, and version
 * compatibility. Pure module (no Electron import) so it can be unit tested with
 * `node --test` and reused by the main process.
 */

const DEFAULT_CONFIG = Object.freeze({
  // "remote" connects to an operator-provided OVF backend (any reachable URL).
  // "local" connects to a backend the user has provisioned on this machine and,
  // optionally, launches a user-configured start command. The desktop app never
  // installs Docker/Python/WSL/Postgres and never starts system services.
  mode: 'remote',
  remoteBaseUrl: 'http://127.0.0.1:8000',
  localBaseUrl: 'http://127.0.0.1:8000',
  // Optional, user-supplied command used to start an already-installed local
  // backend. Empty by default: nothing is spawned unless the user opts in.
  localStartCommand: '',
  localStopOnQuit: true,
  // Backend API major version this desktop build was validated against.
  expectedApiMajor: 0,
  // Development-only: permit a plaintext http:// backend. Production backends
  // must use https://; a non-loopback http URL is rejected unless this is true.
  allowInsecureHttp: false,
  startMinimized: false,
});

const MODES = new Set(['remote', 'local']);

function isLoopbackHost(hostname) {
  if (!hostname) return false;
  const host = hostname.toLowerCase();
  return host === 'localhost' || host === '127.0.0.1' || host === '[::1]' || host === '::1';
}

/**
 * Validate a backend base URL.
 * Returns { ok: true, url } or { ok: false, reason }.
 * Rules:
 *  - must parse as an absolute URL with http/https
 *  - https is always allowed
 *  - http is allowed only for loopback, or when allowInsecureHttp is set
 *  - no credentials, no path beyond "/", no query/fragment
 */
function validateBackendUrl(value, options = {}) {
  const allowInsecureHttp = options.allowInsecureHttp === true;
  if (typeof value !== 'string' || value.trim() === '') {
    return { ok: false, reason: 'Backend URL is required.' };
  }
  let parsed;
  try {
    parsed = new URL(value.trim());
  } catch {
    return { ok: false, reason: 'Backend URL is not a valid absolute URL.' };
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return { ok: false, reason: 'Backend URL must use http:// or https://.' };
  }
  if (parsed.username || parsed.password) {
    return { ok: false, reason: 'Backend URL must not embed credentials.' };
  }
  if (parsed.search || parsed.hash) {
    return { ok: false, reason: 'Backend URL must not contain a query string or fragment.' };
  }
  if (parsed.pathname !== '/' && parsed.pathname !== '') {
    return { ok: false, reason: 'Backend URL must be an origin with no path.' };
  }
  if (parsed.protocol === 'http:' && !isLoopbackHost(parsed.hostname) && !allowInsecureHttp) {
    return {
      ok: false,
      reason: 'Plain http:// is only allowed for localhost. Use https:// for remote backends '
        + '(or enable "Allow insecure HTTP" for controlled development testing).',
    };
  }
  const normalized = `${parsed.protocol}//${parsed.host}`;
  return { ok: true, url: normalized };
}

/** Merge stored/partial config over defaults and clamp invalid values. */
function normalizeConfig(input) {
  const merged = { ...DEFAULT_CONFIG, ...(input && typeof input === 'object' ? input : {}) };
  const mode = MODES.has(merged.mode) ? merged.mode : DEFAULT_CONFIG.mode;
  const allowInsecureHttp = merged.allowInsecureHttp === true;

  const remote = validateBackendUrl(merged.remoteBaseUrl, { allowInsecureHttp });
  const local = validateBackendUrl(merged.localBaseUrl, { allowInsecureHttp });

  return {
    mode,
    remoteBaseUrl: remote.ok ? remote.url : DEFAULT_CONFIG.remoteBaseUrl,
    localBaseUrl: local.ok ? local.url : DEFAULT_CONFIG.localBaseUrl,
    localStartCommand: typeof merged.localStartCommand === 'string' ? merged.localStartCommand : '',
    localStopOnQuit: merged.localStopOnQuit !== false,
    expectedApiMajor: Number.isInteger(merged.expectedApiMajor) ? merged.expectedApiMajor : 0,
    allowInsecureHttp,
    startMinimized: merged.startMinimized === true,
  };
}

/** The active backend base URL for the current mode. */
function activeBaseUrl(config) {
  return config.mode === 'local' ? config.localBaseUrl : config.remoteBaseUrl;
}

/**
 * Compare the backend's reported API version to the version this desktop build
 * expects. Returns { status, message } where status is one of
 * "compatible" | "warning" | "incompatible".
 */
function checkVersionCompatibility(expectedMajor, actualVersion) {
  if (typeof actualVersion !== 'string' || actualVersion.trim() === '') {
    return { status: 'warning', message: 'Backend did not report an API version.' };
  }
  const match = /^(\d+)\.(\d+)\.(\d+)/.exec(actualVersion.trim());
  if (!match) {
    return { status: 'warning', message: `Unrecognized backend API version "${actualVersion}".` };
  }
  const actualMajor = Number(match[1]);
  if (actualMajor !== expectedMajor) {
    return {
      status: 'incompatible',
      message: `Backend API major version ${actualMajor} does not match the expected ${expectedMajor}.`,
    };
  }
  return { status: 'compatible', message: `Backend API ${actualVersion} is compatible.` };
}

module.exports = {
  DEFAULT_CONFIG,
  isLoopbackHost,
  validateBackendUrl,
  normalizeConfig,
  activeBaseUrl,
  checkVersionCompatibility,
};
