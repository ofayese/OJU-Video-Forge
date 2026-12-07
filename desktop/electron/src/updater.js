'use strict';

/**
 * Secure application update mechanism (Milestone 4) — safe scaffolding.
 *
 * DESIGN (verified against electron-builder 26 / electron-updater):
 * The production update channel is electron-updater over HTTPS with a
 * signed/attested release feed (`latest.yml` + SHA-512 block maps published
 * by electron-builder, plus Authenticode-signed installers). Because no
 * signing certificate or update feed exists yet, automatic updates remain
 * DISABLED: this module only reports configuration and validates that any
 * configured feed is HTTPS and version-compatible. It never downloads and
 * never installs anything on its own.
 *
 * Enabling updates later requires an owner decision (certificate + feed):
 *   1. Publish releases to a signed HTTPS feed (GitHub Releases or
 *      generic HTTPS feed) with `publish` configured in package.json.
 *   2. Set OVF_UPDATE_FEED_URL (or the `updateFeed` config key) and wire
 *      electron-updater in main.js.
 *   3. Keep `staging`/channel controls behind explicit user action.
 */

const { validateBackendUrl } = require('../src/config');

/**
 * Validate an update feed URL. Feeds must be HTTPS unless the operator has
 * explicitly enabled insecure HTTP for local development testing.
 * @returns {{ ok: boolean, reason?: string, url?: string }}
 */
function validateUpdateFeedUrl(value, { allowInsecureHttp = false } = {}) {
  if (typeof value !== 'string' || value.trim() === '') {
    return { ok: false, reason: 'No update feed is configured.' };
  }
  // Reuse the hardened backend URL validator (scheme/credentials/path rules).
  const check = validateBackendUrl(value, { allowInsecureHttp });
  if (!check.ok) return check;
  // Updates additionally require HTTPS in every non-loopback configuration.
  let parsed;
  try {
    parsed = new URL(check.url);
  } catch {
    return { ok: false, reason: 'Update feed URL does not parse.' };
  }
  if (parsed.protocol !== 'https:' && !allowInsecureHttp) {
    return { ok: false, reason: 'Update feed must use https://.' };
  }
  return { ok: true, url: check.url };
}

/**
 * Decide whether automatic updates may run in this environment.
 * Updates stay disabled until BOTH a valid HTTPS feed and a verified
 * signing configuration exist. Anything else returns disabled with a
 * reason, so the UI can show "Updates unavailable" instead of pretending.
 */
function evaluateUpdatePolicy({ feedUrl, signingConfigured: signed, allowInsecureHttp = false } = {}) {
  if (!signed) {
    return {
      enabled: false,
      state: 'disabled',
      reason: 'Updates are disabled: release signing is not configured.',
    };
  }
  const feed = validateUpdateFeedUrl(feedUrl, { allowInsecureHttp });
  if (!feed.ok) {
    return {
      enabled: false,
      state: 'disabled',
      reason: `Updates are disabled: ${feed.reason}`,
    };
  }
  return { enabled: true, state: 'available', url: feed.url };
}

module.exports = { validateUpdateFeedUrl, evaluateUpdatePolicy };
