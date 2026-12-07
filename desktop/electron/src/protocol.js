'use strict';

/**
 * Custom application protocol: serves the built renderer over
 * `ovf://app/<path>` from a fixed root directory, and proxies backend API
 * traffic (`/v1/*`, `/health/*`) to the configured OVF backend.
 *
 * Why this instead of file://:
 *  - A real, stable origin lets the SPA use absolute `/assets/...` URLs and
 *    relative API paths exactly as the web build does (the production bundle
 *    is compiled with an empty API base URL and expects same-origin requests).
 *  - Cookies, localStorage, and origin-scoped storage behave like a web origin
 *    rather than the opaque `null` origin file:// gives.
 *  - Path traversal is impossible: requests are resolved against one root and
 *    rejected if they escape it.
 *
 * The API proxy keeps the renderer same-origin (so no CORS, no mixed-content,
 * and the CSP `connect-src 'self'` is sufficient). It forwards the caller's
 * Authorization header untouched; it never injects or stores credentials.
 *
 * The scheme must be registered as privileged BEFORE app `ready`.
 */

const path = require('path');
const { pathToFileURL } = require('url');
// Electron is required lazily: the pure decision functions in this module
// (path resolution, method/URL checks, origin validation) must be importable
// in a headless test runner where the Electron binary is not installed. Only
// the handler-registration and forwarding paths need the real binding.
function electronBinding() {
  // eslint-disable-next-line global-require
  return require('electron');
}
const {
  APP_SCHEME, APP_HOST, filterRequestHeaders, filterResponseHeaders,
  MAX_PROXY_REQUEST_BYTES,
} = require('./security');

function registerAppScheme() {
  const { protocol } = electronBinding();
  protocol.registerSchemesAsPrivileged([
    {
      scheme: APP_SCHEME,
      privileges: {
        standard: true,
        secure: true,
        supportFetchAPI: true,
        corsEnabled: true,
        stream: true,
      },
    },
  ]);
}

const MIME_TYPES = {
  '.html': 'text/html',
  '.js': 'text/javascript',
  '.mjs': 'text/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.map': 'application/json',
  '.webp': 'image/webp',
  '.mp4': 'video/mp4',
  '.webm': 'video/webm',
};

const API_PATH_PREFIXES = ['/v1/', '/health/'];
const ALLOWED_API_METHODS = new Set(['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS']);

function isApiPath(pathname) {
  return API_PATH_PREFIXES.some((prefix) => pathname === prefix.slice(0, -1) || pathname.startsWith(prefix));
}

/** Only same-origin app requests may be proxied; anything else is a 403. */
function isProxyableRequest(request) {
  let method;
  try {
    method = request.method;
  } catch {
    return false;
  }
  if (typeof method !== 'string' || !ALLOWED_API_METHODS.has(method)) return false;
  try {
    const parsed = new URL(request.url);
    return parsed.protocol === `${APP_SCHEME}:` && parsed.host === APP_HOST;
  } catch {
    return false;
  }
}

/**
 * Resolve a request URL path to a file inside `root`, or null if it escapes.
 * SPA fallback: a path with no file extension resolves to index.html so that
 * client-side route refreshes load the app shell.
 */
function resolveRequestPath(root, requestUrl) {
  const parsed = new URL(requestUrl);
  if (parsed.protocol !== `${APP_SCHEME}:` || parsed.host !== APP_HOST) return null;
  let pathname = decodeURIComponent(parsed.pathname || '/');
  if (pathname === '/' || pathname === '') pathname = '/index.html';

  const normalizedRoot = path.resolve(root);
  const candidate = path.resolve(normalizedRoot, `.${pathname}`);
  const relative = path.relative(normalizedRoot, candidate);
  if (relative.startsWith('..') || path.isAbsolute(relative)) return null;

  const hasExtension = path.extname(pathname) !== '';
  if (!hasExtension) {
    return path.join(normalizedRoot, 'index.html');
  }
  return candidate;
}

function contentTypeFor(filePath) {
  return MIME_TYPES[path.extname(filePath).toLowerCase()] || 'application/octet-stream';
}

/** Proxy an ovf://app API request to the backend origin, preserving method/headers/body. */
async function proxyToBackend(request, backendBaseUrl) {
  if (!isProxyableRequest(request)) {
    return new Response(JSON.stringify({ detail: 'Proxy request not allowed.' }), {
      status: 403,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (!backendBaseUrl) {
    return new Response(
      JSON.stringify({ detail: 'No backend is configured. Open Settings to connect one.' }),
      { status: 502, headers: { 'content-type': 'application/json' } },
    );
  }
  // The backend origin comes from configuration, never from the request; the
  // renderer can only choose an API path, not a destination. This structural
  // URL check does not establish that the destination is safe to contact.
  if (!validateBackendOriginStructure(backendBaseUrl).ok) {
    return new Response(JSON.stringify({ detail: 'Backend origin is not allowed.' }), {
      status: 502,
      headers: { 'content-type': 'application/json' },
    });
  }
  const incoming = new URL(request.url);
  const target = `${backendBaseUrl.replace(/\/+$/, '')}${incoming.pathname}${incoming.search}`;
  const hasBody = !['GET', 'HEAD'].includes(request.method);
  if (hasBody) {
    const contentLength = request.headers.get('content-length');
    // Content-Length is only an early-rejection hint. A missing header must
    // not be interpreted as a zero-length body; the stream is always capped
    // below using the bytes actually received.
    const length = contentLength === null ? null : Number(contentLength);
    if (length !== null && Number.isFinite(length) && length > MAX_PROXY_REQUEST_BYTES) {
      return new Response(JSON.stringify({ detail: 'Request body exceeds the desktop proxy limit.' }), {
        status: 413,
        headers: { 'content-type': 'application/json' },
      });
    }
  }
  try {
    let requestBody;
    if (hasBody && request.body) {
      const reader = request.body.getReader();
      const chunks = [];
      let totalBytes = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (value.byteLength > MAX_PROXY_REQUEST_BYTES - totalBytes) {
          // Cancellation is best-effort; do not let a cancellation failure
          // turn an oversized request into a backend-unreachable response.
          try {
            await reader.cancel();
          } catch {
            // The request is rejected below regardless.
          }
          return new Response(JSON.stringify({ detail: 'Request body exceeds the desktop proxy limit.' }), {
            status: 413,
            headers: { 'content-type': 'application/json' },
          });
        }
        chunks.push(value);
        totalBytes += value.byteLength;
      }
      requestBody = new Uint8Array(totalBytes);
      let offset = 0;
      for (const chunk of chunks) {
        requestBody.set(chunk, offset);
        offset += chunk.byteLength;
      }
    }
    const forwarded = new Request(target, {
      method: request.method,
      headers: filterRequestHeaders(request.headers),
      body: requestBody,
      redirect: 'manual',
      // Required by the fetch spec when streaming a request body.
      ...(hasBody && requestBody ? { duplex: 'half' } : {}),
    });
    const { net } = electronBinding();
    const response = await net.fetch(forwarded);
    const headers = filterResponseHeaders(response.headers);
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers,
    });
  } catch (error) {
    return new Response(
      JSON.stringify({ detail: `Backend unreachable: ${error.message}` }),
      { status: 502, headers: { 'content-type': 'application/json' } },
    );
  }
}

/**
 * Structurally validate the configured backend URL as an HTTP(S) origin
 * without credentials, path, query, or fragment. This is not a destination
 * safety or SSRF guard: it does not resolve hostnames or block loopback,
 * private, or link-local destinations. Only configure trusted backend URLs.
 * @returns {{ ok: boolean, reason?: string }}
 */
function validateBackendOriginStructure(backendBaseUrl) {
  if (!backendBaseUrl) return { ok: false, reason: 'no backend configured' };
  let parsed;
  try {
    parsed = new URL(backendBaseUrl);
  } catch {
    return { ok: false, reason: 'backend URL does not parse' };
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
    return { ok: false, reason: 'backend scheme not allowed' };
  }
  if (parsed.pathname !== '/' && parsed.pathname !== '') {
    return { ok: false, reason: 'backend URL must be an origin' };
  }
  if (parsed.search || parsed.hash) {
    return { ok: false, reason: 'backend URL must not carry query/fragment' };
  }
  if (parsed.username || parsed.password) {
    return { ok: false, reason: 'backend URL must not embed credentials' };
  }
  return { ok: true };
}

/**
 * Register the protocol handler for `ovf://app`.
 * @param {string} rendererRoot directory containing index.html + assets/
 * @param {() => string} getBackendBaseUrl returns the active backend origin
 */
function registerAppProtocol(rendererRoot, getBackendBaseUrl = () => '') {
  const { protocol } = electronBinding();
  protocol.handle(APP_SCHEME, async (request) => {
    let parsed;
    try {
      parsed = new URL(request.url);
    } catch {
      return new Response('Bad request', { status: 400 });
    }
    if (parsed.protocol !== `${APP_SCHEME}:` || parsed.host !== APP_HOST) {
      return new Response('Not found', { status: 404 });
    }

    if (isApiPath(parsed.pathname)) {
      return proxyToBackend(request, getBackendBaseUrl());
    }

    const filePath = resolveRequestPath(rendererRoot, request.url);
    if (!filePath) {
      return new Response('Not found', { status: 404, headers: { 'content-type': 'text/plain' } });
    }
    try {
      // net.fetch on a file URL streams bytes with correct range support.
      const { net } = electronBinding();
      return await net.fetch(pathToFileURL(filePath).toString());
    } catch {
      return new Response('Not found', { status: 404, headers: { 'content-type': 'text/plain' } });
    }
  });
}

module.exports = {
  registerAppScheme,
  registerAppProtocol,
  resolveRequestPath,
  contentTypeFor,
  isApiPath,
  isProxyableRequest,
  validateBackendOriginStructure,
  proxyToBackend,
  MIME_TYPES,
};
