import { useEffect, useState } from "react";
import { getDesktopBridge } from "../../desktop/bridge";
import type { DesktopConfig, DesktopVersionInfo } from "../../desktop/types";
import { Badge, Button, Input, Panel, SegmentedControl, Switch, SettingsIcon, ServerIcon, InfoIcon } from "../components";

/**
 * Settings workspace. Desktop connection settings live in Electron's config
 * (main process); the "Inspector" toggle is the persisted UI preference. The
 * screen never holds credentials and never writes a bearer token anywhere.
 */
export function SettingsWorkspace() {
  const bridge = getDesktopBridge();
  const [config, setConfig] = useState<DesktopConfig | null>(null);
  const [status, setStatus] = useState<{ state: string; baseUrl?: string } | null>(null);
  const [version, setVersion] = useState<DesktopVersionInfo | null>(null);
  const [draft, setDraft] = useState<DesktopConfig | null>(null);
  const [testResult, setTestResult] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!bridge) return;
    let live = true;
    void bridge.getConfig().then((value) => { if (live) { setConfig(value); setDraft(value); } });
    void bridge.getBackendStatus().then((value) => { if (live) setStatus({ state: value.state, baseUrl: value.baseUrl }); });
    void bridge.getVersionInfo().then((value) => { if (live) setVersion(value); });
    const offStatus = bridge.onBackendStatus((value) => setStatus({ state: value.state, baseUrl: value.baseUrl }));
    return () => { live = false; offStatus(); };
  }, [bridge]);

  async function save() {
    if (!bridge || !draft) return;
    setBusy(true);
    try {
      const next = await bridge.setConfig(draft);
      setConfig(next); setDraft(next);
      setTestResult("Settings saved.");
    } finally { setBusy(false); }
  }

  async function test() {
    if (!bridge || !draft) return;
    setBusy(true); setTestResult("Testing…");
    try {
      const url = draft.mode === "local" ? draft.localBaseUrl : draft.remoteBaseUrl;
      const result = await bridge.testBackend(url);
      if (result.ok && result.report) {
        const v = result.report.identity?.version ? ` (API ${result.report.identity.version})` : "";
        setTestResult(`Reachable${v}.`);
      } else {
        setTestResult(result.reason || result.report?.error || "Backend unreachable.");
      }
    } finally { setBusy(false); }
  }

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Settings</p>
        <h2>Connection & preferences</h2>
        <p className="ovf-lede">Where this app talks to the backend, plus a few interface preferences. Sensitive values never leave this machine.</p>
      </div>
    </section>

    {!bridge ? (
      <Panel title="Connection" padding="md">
        <div className="ovf-notice ovf-notice-info">
          <ServerIcon size={16} />
          <span>Running in a browser: connection is handled by the web server. Open the desktop app for local/remote backend settings.</span>
        </div>
        <ServiceStatus status={status} />
      </Panel>
    ) : <div className="ovf-grid ovf-grid-2">
      <Panel title="Backend connection" subtitle="Choose how the desktop app reaches the API" padding="md" icon={<ServerIcon size={16} />}>
        <ServiceStatus status={status} />
        {draft ? <div className="ovf-stack-sm">
          <SegmentedControl label="Connection mode" value={draft.mode} onChange={(value) => setDraft({ ...draft, mode: value })}
            options={[{ value: "local", label: "Local backend" }, { value: "remote", label: "Remote backend" }]} />
          <Input label="Remote backend URL" value={draft.remoteBaseUrl} onChange={(event) => setDraft({ ...draft, remoteBaseUrl: event.target.value })} />
          <Input label="Local backend URL" value={draft.localBaseUrl} onChange={(event) => setDraft({ ...draft, localBaseUrl: event.target.value })} />
          {draft.mode === "local" && <Input label="Optional local start command" value={draft.localStartCommand}
            placeholder="e.g. docker compose up -d api worker" helperText="Advanced. Nothing is installed or started for you."
            onChange={(event) => setDraft({ ...draft, localStartCommand: event.target.value })} />}
          <Switch label="Allow plain http:// for non-localhost backends" description="Controlled development only."
            checked={draft.allowInsecureHttp} onChange={(checked) => setDraft({ ...draft, allowInsecureHttp: checked })} />
          {testResult && <p role="status" className="ovf-notice">{testResult}</p>}
          <div className="ovf-row">
            <Button variant="secondary" onClick={() => void test()} disabled={busy}>Test connection</Button>
            <Button onClick={() => void save()} disabled={busy}>Save settings</Button>
          </div>
        </div> : config === null ? <p className="ovf-muted">Loading desktop configuration…</p> : null}
      </Panel>

      <Panel title="About & versions" subtitle="What is running" padding="md" icon={<InfoIcon size={16} />}>
        {version ? <dl className="ovf-detail-list">
          <div className="ovf-detail"><dt>App version</dt><dd>{version.appVersion}</dd></div>
          <div className="ovf-detail"><dt>Electron</dt><dd>{version.electron}</dd></div>
          <div className="ovf-detail"><dt>Chromium</dt><dd>{version.chrome}</dd></div>
          <div className="ovf-detail"><dt>Node</dt><dd>{version.node}</dd></div>
          <div className="ovf-detail"><dt>Platform</dt><dd>{version.platform} {version.arch}</dd></div>
        </dl> : <p className="ovf-muted">Loading version information…</p>}
        <p className="ovf-meta" style={{ marginTop: "var(--space-3)" }}>Security posture: context isolation, sandbox, ovf:// protocol and IPC allowlist are all on. Session tokens live only in app memory.</p>
      </Panel>
    </div>}

    {bridge && <Panel title="This device" subtitle="Local, private by default" padding="md" icon={<SettingsIcon size={16} />}>
      <div className="ovf-row">
        <Badge variant="success" dot>Private: nothing leaves this machine</Badge>
        <Badge variant="neutral">Bearer session in memory only</Badge>
      </div>
    </Panel>}
  </div>;
}

function ServiceStatus({ status }: { status: { state: string; baseUrl?: string } | null }) {
  return <div className="ovf-row">
    <span className={`ovf-status-chip ${status?.state === "online" ? "online" : "offline"}`}>
      <span className="dot" aria-hidden="true" />
      {status?.state === "online" ? "Backend connected" : status?.state === "offline" ? "Backend offline" : "Checking backend"}
    </span>
    {status?.baseUrl && <span className="ovf-mono">{status.baseUrl}</span>}
  </div>;
}
