import { useCallback, useEffect, useState } from "react";
import { getDesktopBridge } from "./bridge";
import type {
  DesktopBackendStatus,
  DesktopConfig,
  DesktopMenuAction,
  DesktopRecentProject,
  DesktopVersionInfo,
} from "./types";

/**
 * Desktop-only chrome: backend connection status, a settings dialog, an About
 * panel and a recent-projects list. Rendered only inside the Electron shell;
 * the web application never mounts it. It deliberately holds no credentials —
 * the bearer session stays in the web app's memory.
 */
export function DesktopChrome({ onMenuAction, session }: { onMenuAction?: (action: DesktopMenuAction) => void; session?: { token: string } }) {
  const bridge = getDesktopBridge();
  const [status, setStatus] = useState<DesktopBackendStatus | null>(null);
  const [config, setConfig] = useState<DesktopConfig | null>(null);
  const [recent, setRecent] = useState<DesktopRecentProject[]>([]);
  const [showSettings, setShowSettings] = useState(false);
  const [showAbout, setShowAbout] = useState(false);

  useEffect(() => {
    if (!bridge) return;
    let live = true;
    void bridge.getConfig().then((value) => { if (live) setConfig(value); });
    void bridge.getBackendStatus().then((value) => { if (live) setStatus(value); });
    void bridge.getRecentProjects().then((value) => { if (live) setRecent(value); });
    const offStatus = bridge.onBackendStatus((value) => setStatus(value));
    const offPrefs = bridge.onPreferenceChanged((value) => setConfig(value));
    const offMenu = bridge.onMenuAction((action) => {
      if (action === "open-settings") setShowSettings(true);
      else if (action === "open-about") setShowAbout(true);
      else onMenuAction?.(action);
    });
    return () => { live = false; offStatus(); offPrefs(); offMenu(); };
  }, [bridge, onMenuAction]);

  const refresh = useCallback(async () => {
    if (!bridge) return;
    const value = await bridge.getBackendStatus();
    setStatus(value);
  }, [bridge]);

  // Route desktop-chrome action buttons through the same menu-action path the
  // native menu (Ctrl+N/O/E) uses. The real create/open/export behavior lives
  // in the Workspace component; the chrome never invents project records.
  function handleAction(action: DesktopMenuAction) {
    if (!session) return;
    onMenuAction?.(action);
  }

  const handleNewClick = session ? () => handleAction("new-project") : undefined;
  const handleOpenClick = session ? () => handleAction("open-project") : undefined;
  const handleExportClick = session ? () => handleAction("export") : undefined;

  if (!bridge) return null;

  const online = status?.state === "online";
  const label = status ? (online ? "Connected" : "Disconnected") : "Checking…";
  const dotClass = online ? "ovf-status-dot online" : "ovf-status-dot offline";

  return (
    <div className="ovf-desktop-chrome">
      <div className="ovf-desktop-statusbar" role="status" aria-live="polite">
        <span className={dotClass} aria-hidden="true" />
        <span className="ovf-desktop-status-text">
          Backend: {label}{status?.baseUrl ? ` · ${status.baseUrl}` : ""}
        </span>
        <button type="button" className="quiet-button" onClick={() => void refresh()}>Recheck</button>
        <button type="button" className="quiet-button" onClick={() => setShowSettings(true)}>Settings</button>
        <button type="button" className="quiet-button" onClick={() => setShowAbout(true)}>About</button>
      </div>
      {recent.length > 0 && (
        <div className="ovf-desktop-recent">
          <span>Recent:</span>
          <ul>{recent.slice(0, 5).map((project) => (
            <li key={project.id}>
              {session ? (
                <a href="#open-project:" className="nav-link">
                  {project.name} — Open
                </a>
              ) : (
                <span title="Sign in to open recent projects">{project.name}</span>
              )}
            </li>
          ))}</ul>
        </div>
      )}
      {session ? (
        <nav aria-label="Workspace actions" className="ovf-desktop-actions">
          <button type="button" className="primary-button" onClick={handleNewClick}>
            New Project (Ctrl+N)
          </button>
          <button type="button" className="secondary-button" onClick={handleOpenClick}>
            Open Project (Ctrl+O)
          </button>
          <button type="button" className="quiet-button" onClick={handleExportClick}>
            Export (Ctrl+E)
          </button>
        </nav>
      ) : (
        <div className="ovf-desktop-auth-notice">
          <span>Sign in to create, open, and export projects.</span>
        </div>
      )}
      {showSettings && config && (
        <SettingsDialog config={config} onChange={setConfig} onClose={() => setShowSettings(false)} />
      )}
      {showAbout && <AboutDialog onClose={() => setShowAbout(false)} />}
    </div>
  );
}

function SettingsDialog({ config, onChange, onClose }: {
  config: DesktopConfig;
  onChange: (config: DesktopConfig) => void;
  onClose: () => void;
}) {
  const bridge = getDesktopBridge();
  const [draft, setDraft] = useState<DesktopConfig>(config);
  const [testResult, setTestResult] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    if (!bridge) return;
    setBusy(true);
    try {
      const next = await bridge.setConfig(draft);
      onChange(next);
      onClose();
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    if (!bridge) return;
    setBusy(true);
    setTestResult("Testing…");
    try {
      const url = draft.mode === "local" ? draft.localBaseUrl : draft.remoteBaseUrl;
      const result = await bridge.testBackend(url);
      if (result.ok && result.report) {
        const version = result.report.identity?.version ? ` (API ${result.report.identity.version})` : "";
        setTestResult(`Reachable${version}.`);
      } else {
        setTestResult(result.reason || result.report?.error || "Backend unreachable.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ovf-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="ovf-settings-heading">
      <section className="ovf-modal">
        <h2 id="ovf-settings-heading">Connection settings</h2>
        <fieldset>
          <legend>Connection mode</legend>
          <label>
            <input type="radio" name="mode" checked={draft.mode === "remote"}
              onChange={() => setDraft({ ...draft, mode: "remote" })} />
            Remote backend (operator-provided URL)
          </label>
          <label>
            <input type="radio" name="mode" checked={draft.mode === "local"}
              onChange={() => setDraft({ ...draft, mode: "local" })} />
            Local backend (already installed on this machine)
          </label>
        </fieldset>
        <label htmlFor="remote-url">Remote backend URL</label>
        <input id="remote-url" value={draft.remoteBaseUrl}
          onChange={(event) => setDraft({ ...draft, remoteBaseUrl: event.target.value })} />
        <label htmlFor="local-url">Local backend URL</label>
        <input id="local-url" value={draft.localBaseUrl}
          onChange={(event) => setDraft({ ...draft, localBaseUrl: event.target.value })} />
        {draft.mode === "local" && (
          <>
            <label htmlFor="local-command">Optional local start command (advanced; nothing is installed for you)</label>
            <input id="local-command" value={draft.localStartCommand} placeholder="e.g. docker compose up -d api worker"
              onChange={(event) => setDraft({ ...draft, localStartCommand: event.target.value })} />
          </>
        )}
        <label className="ovf-checkbox">
          <input type="checkbox" checked={draft.allowInsecureHttp}
            onChange={(event) => setDraft({ ...draft, allowInsecureHttp: event.target.checked })} />
          Allow plain http:// for non-localhost backends (controlled development only)
        </label>
        {testResult && <p role="status" className="notice">{testResult}</p>}
        <div className="ovf-modal-actions">
          <button type="button" className="secondary" onClick={() => void test()} disabled={busy}>Test connection</button>
          <button type="button" className="primary" onClick={() => void save()} disabled={busy}>Save</button>
          <button type="button" className="quiet-button" onClick={onClose} disabled={busy}>Cancel</button>
        </div>
      </section>
    </div>
  );
}

function AboutDialog({ onClose }: { onClose: () => void }) {
  const bridge = getDesktopBridge();
  const [info, setInfo] = useState<DesktopVersionInfo | null>(null);
  useEffect(() => {
    void bridge?.getVersionInfo().then(setInfo);
  }, [bridge]);
  return (
    <div className="ovf-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="ovf-about-heading">
      <section className="ovf-modal">
        <h2 id="ovf-about-heading">About OJU Video Forge</h2>
        {info ? (
          <dl className="ovf-about-grid">
            <dt>Version</dt><dd>{info.appVersion}</dd>
            <dt>Electron</dt><dd>{info.electron}</dd>
            <dt>Chromium</dt><dd>{info.chrome}</dd>
            <dt>Node</dt><dd>{info.node}</dd>
            <dt>Platform</dt><dd>{info.platform} {info.arch}</dd>
          </dl>
        ) : <p>Loading version information…</p>}
        <p className="fine-print">Unsigned development release candidate.</p>
        <div className="ovf-modal-actions">
          <button type="button" className="primary" onClick={onClose}>Close</button>
        </div>
      </section>
    </div>
  );
}
