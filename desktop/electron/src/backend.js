'use strict';

/**
 * Backend connection manager. Pure module with an injected `fetch` so the
 * connection logic can be unit tested without Electron or a live server.
 *
 * Responsibilities:
 *  - probe liveness (/health/live) and readiness (/health/ready)
 *  - read backend identity/version (/openapi.json -> info.title/version)
 *  - classify errors into actionable diagnostics
 *  - verify TLS by relying on Node's default certificate validation; we never
 *    disable it and never add a permissive agent.
 */

const DEFAULT_TIMEOUT_MS = 8000;

function joinUrl(baseUrl, path) {
  return `${baseUrl.replace(/\/+$/, '')}${path}`;
}

function describeNetworkError(error) {
  const code = error && (error.code || (error.cause && error.cause.code));
  if (code === 'ENOTFOUND' || code === 'EAI_AGAIN') {
    return 'The backend host could not be resolved. Check the URL and your network.';
  }
  if (code === 'ECONNREFUSED') {
    return 'The backend refused the connection. Is it running and reachable on that address?';
  }
  if (code === 'ETIMEDOUT' || (error && error.name === 'TimeoutError')) {
    return 'The backend did not respond in time.';
  }
  if (code === 'CERT_HAS_EXPIRED') {
    return 'The backend TLS certificate has expired.';
  }
  if (code === 'DEPTH_ZERO_SELF_SIGNED_CERT' || code === 'SELF_SIGNED_CERT_IN_CHAIN'
    || code === 'UNABLE_TO_VERIFY_LEAF_SIGNATURE') {
    return 'The backend TLS certificate could not be verified. A trusted certificate is required.';
  }
  return error && error.message ? error.message : 'The backend could not be reached.';
}

async function timedFetch(fetchImpl, url, options, timeoutMs, consumeResponse = response => response) {
  const controller = new AbortController();
  let timer;
  try {
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => {
        const timeoutError = new Error('Request timed out');
        timeoutError.name = 'TimeoutError';
        controller.abort();
        reject(timeoutError);
      }, timeoutMs);
    });
    const request = (async () => {
      const response = await fetchImpl(url, { ...options, signal: controller.signal, redirect: 'error' });
      return consumeResponse(response);
    })();
    return await Promise.race([request, deadline]);
  } catch (error) {
    if (error && error.name === 'AbortError') {
      const timeoutError = new Error('Request timed out');
      timeoutError.name = 'TimeoutError';
      throw timeoutError;
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Probe a backend and return a diagnostic report.
 * @returns {Promise<{
 *   reachable: boolean, live: boolean, ready: boolean,
 *   identity: {title?: string, version?: string} | null,
 *   dependencies?: object, error?: string,
 *   https: boolean
 * }>}
 */
async function probeBackend(baseUrl, { fetchImpl = globalThis.fetch, timeoutMs = DEFAULT_TIMEOUT_MS } = {}) {
  const report = {
    reachable: false,
    live: false,
    ready: false,
    identity: null,
    dependencies: null,
    https: baseUrl.startsWith('https://'),
  };

  // 1. Liveness — the cheapest, most reliable reachability signal.
  try {
    const liveResponse = await timedFetch(fetchImpl, joinUrl(baseUrl, '/health/live'), { method: 'GET' }, timeoutMs);
    report.reachable = true;
    report.live = liveResponse.ok;
  } catch (error) {
    report.error = describeNetworkError(error);
    return report;
  }

  // 2. Readiness — a 503 with a JSON body is still a valid answer (not ready yet).
  try {
    const readiness = await timedFetch(fetchImpl, joinUrl(baseUrl, '/health/ready'), { method: 'GET' }, timeoutMs, async response => {
      let dependencies = null;
      try {
        dependencies = await response.json();
      } catch {
        // A missing or invalid body does not change the readiness status.
      }
      return { ready: response.status === 200, dependencies };
    });
    report.ready = readiness.ready;
    report.dependencies = readiness.dependencies;
  } catch {
    // Readiness is optional for connectivity; a reachable backend that does not
    // expose it is still usable for authentication.
  }

  // 3. Identity + version from the OpenAPI document.
  try {
    report.identity = await timedFetch(fetchImpl, joinUrl(baseUrl, '/openapi.json'), { method: 'GET' }, timeoutMs, async response => {
      if (!response.ok) return null;
      const schema = await response.json();
      const info = schema && schema.info ? schema.info : {};
      return { title: info.title, version: info.version };
    });
  } catch {
    report.identity = null;
  }

  return report;
}

/**
 * Classify an HTTP status into an authentication-friendly outcome without ever
 * sending credentials. A 401/403 on /v1/auth/session proves the auth surface is
 * present; a 404 proves it is not.
 */
async function probeAuthSurface(baseUrl, { fetchImpl = globalThis.fetch, timeoutMs = DEFAULT_TIMEOUT_MS } = {}) {
  try {
    const response = await timedFetch(fetchImpl, joinUrl(baseUrl, '/v1/auth/session'), { method: 'GET' }, timeoutMs);
    if (response.status === 401 || response.status === 403) {
      return { available: true, reason: 'Authentication endpoint present (requires sign-in).' };
    }
    if (response.status === 200) {
      return { available: true, reason: 'Authentication endpoint present.' };
    }
    if (response.status === 404) {
      return { available: false, reason: 'This backend does not expose the local auth endpoint.' };
    }
    return { available: false, reason: `Unexpected auth probe response (${response.status}).` };
  } catch (error) {
    return { available: false, reason: describeNetworkError(error) };
  }
}

module.exports = { probeBackend, probeAuthSurface, describeNetworkError, joinUrl };
