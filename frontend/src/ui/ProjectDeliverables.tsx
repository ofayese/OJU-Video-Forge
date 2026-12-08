import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type {
  Deliverable,
  DeliverableArtifact,
  DeliverableList,
  DeliveryState,
} from "../api/types";

const errorText = (error: unknown) => (error instanceof Error ? error.message : "Request failed.");

const STATE_LABELS: Record<DeliveryState, string> = {
  approved: "Approved deliverable",
  awaiting_review: "Awaiting human review",
  processing: "Still processing",
  rejected: "Rejected by review",
  failed: "Generation failed",
  missing_artifact: "Approved, artifact missing",
};

/** Approved outputs are the only ones labelled final. Everything else is stated. */
const STATE_TONE: Record<DeliveryState, "good" | "warn" | "bad"> = {
  approved: "good",
  awaiting_review: "warn",
  processing: "warn",
  rejected: "bad",
  failed: "bad",
  missing_artifact: "bad",
};

const KIND_LABELS: Record<string, string> = {
  video: "MP4 video",
  audio: "Narration audio",
  subtitles: "Subtitles",
  provenance: "Provenance",
  other: "File",
};

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) return "—";
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC");
}

function shortHash(value: string | null | undefined): string {
  if (!value) return "—";
  return value.slice(0, 12);
}

/** Native-save a streamed blob. The browser lets the user pick the location. */
function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // Revoking immediately can cancel the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

function videoArtifact(item: Deliverable): DeliverableArtifact | undefined {
  return item.artifacts.find((artifact) => artifact.kind === "video");
}

/**
 * Delivery actions are only offered for an output that can actually be fetched.
 * A processing or failed job has a video record in some states, but nothing a
 * user may download yet, so the card states the reason instead of showing a
 * button that would 409.
 */
function actionsAvailable(item: Deliverable): boolean {
  return item.delivery_ready || item.review_access;
}

function subtitleArtifact(item: Deliverable): DeliverableArtifact | undefined {
  return item.artifacts.find(
    (artifact) => artifact.kind === "subtitles" && artifact.media_type === "text/vtt",
  );
}

function downloadables(item: Deliverable): DeliverableArtifact[] {
  return item.artifacts.filter(
    (artifact) => artifact.downloadable && artifact.kind !== "provenance",
  );
}

/**
 * Whether the product carries narration audio, stated from evidence only.
 * A timeline render has no audio track, so it is never described as narrated.
 */
export function audioLabel(item: Deliverable): string {
  if (!item.has_narration) return "No audio track";
  const seconds = item.audio_duration_seconds;
  if (seconds && seconds > 0) return `Narration audio (${formatDuration(seconds)})`;
  return "Narration audio";
}

export function ProjectDeliverables({ projectId, token, refreshKey = 0 }: {
  projectId: string;
  token: string;
  refreshKey?: number;
}) {
  const [data, setData] = useState<DeliverableList | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [detailFor, setDetailFor] = useState<string>("");
  const [actionError, setActionError] = useState("");
  const [action, setAction] = useState("");
  const [preview, setPreview] = useState<{ jobId: string; src: string; track?: string } | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const live = useRef(true);
  const previewUrls = useRef<string[]>([]);

  function releasePreview() {
    for (const url of previewUrls.current) URL.revokeObjectURL(url);
    previewUrls.current = [];
    setPreview(null);
  }

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      releasePreview();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let active = true;
    setBusy(true);
    setError("");
    api.listDeliverables(projectId, token)
      .then((result) => {
        if (!active || !live.current) return;
        setData(result);
        releasePreview();
      })
      .catch((reason: unknown) => {
        if (!active || !live.current) return;
        setData(null);
        setError(errorText(reason));
      })
      .finally(() => {
        if (active && live.current) setBusy(false);
      });
    return () => {
      active = false;
    };
    // refreshKey lets the parent re-load this section when a new output exists.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, token, refreshKey]);

  /**
   * Real playback needs Range requests, so the <video> element streams from the
   * server rather than from a buffered blob. That request cannot carry the
   * bearer, so the API mints a ticket bound to this exact artifact; the session
   * is re-checked server-side and the ticket expires in minutes.
   */
  async function openPreview(item: Deliverable) {
    const video = videoArtifact(item);
    if (!video || action) return;
    setAction(`preview:${item.job_id}`);
    setActionError("");
    try {
      releasePreview();
      const ticket = await api.createMediaTicket(projectId, item.job_id, video.id, token);
      if (!live.current) return;
      const caption = subtitleArtifact(item);
      let trackUrl: string | undefined;
      if (caption) {
        const captionTicket = await api.createMediaTicket(projectId, item.job_id, caption.id, token);
        trackUrl = `${captionTicket.url}?kind=subtitles&ticket=${encodeURIComponent(captionTicket.ticket)}`;
        previewUrls.current.push(trackUrl);
      }
      const src = `${ticket.url}?ticket=${encodeURIComponent(ticket.ticket)}`;
      previewUrls.current.push(src);
      if (!live.current) return;
      setPreview({ jobId: item.job_id, src, track: trackUrl });
    } catch (reason) {
      if (live.current) setActionError(errorText(reason));
    } finally {
      if (live.current) setAction("");
    }
  }

  async function download(item: Deliverable, artifact: DeliverableArtifact) {
    const label = `artifact:${item.job_id}:${artifact.id}`;
    if (action) return;
    setAction(label);
    setActionError("");
    try {
      const result = await api.downloadDeliverable(projectId, item.job_id, artifact.id, token);
      if (live.current) saveBlob(result.blob, result.filename);
    } catch (reason) {
      if (live.current) setActionError(errorText(reason));
    } finally {
      if (live.current) setAction("");
    }
  }

  async function downloadPackage(item: Deliverable) {
    const label = `package:${item.job_id}`;
    if (action) return;
    setAction(label);
    setActionError("");
    try {
      const result = await api.downloadDeliverablePackage(projectId, item.job_id, token);
      if (live.current) saveBlob(result.blob, result.filename);
    } catch (reason) {
      if (live.current) setActionError(errorText(reason));
    } finally {
      if (live.current) setAction("");
    }
  }

  const items = data?.deliverables ?? [];
  const approved = items.filter((item) => item.delivery_ready);
  const visible = historyOpen ? items : approved;

  return <DeliverablesView
    data={data}
    busy={busy}
    error={error}
    actionError={actionError}
    action={action}
    approvedCount={approved.length}
    visible={visible}
    historyOpen={historyOpen}
    detailFor={detailFor}
    previewJobId={preview?.jobId ?? ""}
    preview={preview}
    onToggleHistory={() => setHistoryOpen(!historyOpen)}
    onToggleDetail={(jobId) => setDetailFor(detailFor === jobId ? "" : jobId)}
    onPreview={(item) => void openPreview(item)}
    onClosePreview={releasePreview}
    onDownload={(item, artifact) => void download(item, artifact)}
    onPackage={(item) => void downloadPackage(item)}
  />;
}

/**
 * The section's markup, separated from data loading so it can be rendered and
 * inspected directly (server-side rendering in tests) rather than only in a
 * browser. Every state the user can reach has an explicit branch here.
 */
export function DeliverablesView({ data, busy, error, actionError, action, approvedCount,
  visible, historyOpen, detailFor, previewJobId, preview, onToggleHistory, onToggleDetail,
  onPreview, onClosePreview, onDownload, onPackage }: {
  data: DeliverableList | null;
  busy: boolean;
  error: string;
  actionError: string;
  action: string;
  approvedCount: number;
  visible: Deliverable[];
  historyOpen: boolean;
  detailFor: string;
  previewJobId: string;
  preview: { jobId: string; src: string; track?: string } | null;
  onToggleHistory: () => void;
  onToggleDetail: (jobId: string) => void;
  onPreview: (item: Deliverable) => void;
  onClosePreview: () => void;
  onDownload: (item: Deliverable, artifact: DeliverableArtifact) => void;
  onPackage: (item: Deliverable) => void;
}) {
  const items = data?.deliverables ?? [];
  const hasApproved = items.some((item) => item.delivery_ready);
  return <section className="ovf-panel" aria-labelledby="deliverables-heading">
    <header className="ovf-panel-head">
      <div className="ovf-panel-titles">
        <h2 id="deliverables-heading">Project Deliverables</h2>
        <p>{approvedCount} approved · {items.length} recorded output{items.length === 1 ? "" : "s"}</p>
      </div>
      {items.length > 0 && <div className="ovf-panel-action">
        <button type="button" className="ovf-button ovf-button-secondary ovf-button-sm" onClick={onToggleHistory}>
          {historyOpen ? "Show approved only" : `Show all outputs and history (${items.length})`}
        </button>
      </div>}
    </header>
    <div className="ovf-panel-body ovf-panel-pad-md ovf-stack-sm">
      <p className="ovf-meta">Approved videos are ready to preview and download here — no Docker, command line, or file paths needed. Files are the exact stored artifacts; each download states its SHA-256 so you can verify integrity.</p>

      {busy && <p role="status" className="ovf-muted">Loading deliverables…</p>}
      {error && <div role="alert" className="ovf-notice ovf-notice-danger"><strong>{error}</strong></div>}

      {!busy && !error && data && items.length === 0 && <div className="ovf-empty-state">
        <p className="ovf-empty-title">No completed outputs yet</p>
        <p className="ovf-empty-description">When a narration finishes and a reviewer approves it, it appears here automatically.</p>
      </div>}

      {!busy && !error && data && items.length > 0 && !hasApproved && <div className="ovf-empty-state">
        <p className="ovf-empty-title">Nothing is approved yet</p>
        <p className="ovf-empty-description">There is no final deliverable to hand out until a human reviewer approves one.</p>
      </div>}

      {data && data.excluded_count > 0 && <p className="ovf-meta">
        {data.excluded_count} record(s) are withheld by the incident-exclusion safeguard and cannot be downloaded.
      </p>}

      {actionError && <div role="alert" className="ovf-notice ovf-notice-danger"><strong>{actionError}</strong></div>}

      {visible.length > 0 && <div className="ovf-card-grid">
        {visible.map((item) => <DeliverableCard
          key={item.job_id}
          item={item}
          action={action}
          detailOpen={detailFor === item.job_id}
          preview={previewJobId === item.job_id ? preview : null}
          onToggleDetail={() => onToggleDetail(item.job_id)}
          onPreview={() => onPreview(item)}
          onClosePreview={onClosePreview}
          onDownload={(artifact) => onDownload(item, artifact)}
          onPackage={() => onPackage(item)}
        />)}
      </div>}
    </div>
  </section>;
}

/** One product card. Exported so its markup can be asserted directly. */
export function DeliverableCard({ item, action, detailOpen, preview, onToggleDetail, onPreview,
  onClosePreview, onDownload, onPackage }: {
    item: Deliverable;
    action: string;
    detailOpen: boolean;
    preview: { src: string; track?: string } | null;
    onToggleDetail: () => void;
    onPreview: () => void;
    onClosePreview: () => void;
    onDownload: (artifact: DeliverableArtifact) => void;
    onPackage: () => void;
  }) {
  const video = videoArtifact(item);
  const files = actionsAvailable(item) ? downloadables(item) : [];
  const busy = action !== "";
  const tone = STATE_TONE[item.delivery_state] ?? "warn";
  return <article className="ovf-card ovf-card-pad-md" style={{ display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
    <div className="ovf-between" style={{ alignItems: "flex-start" }}>
      <div style={{ minWidth: 0 }}>
        <strong style={{ color: "var(--color-text-primary)" }}>{item.product_name}</strong>
        <p className="ovf-meta" style={{ marginTop: 2 }}>{item.product_type}</p>
      </div>
      <span className={`ovf-badge ovf-badge-sm ${tone === "good" ? "ovf-badge-success" : tone === "bad" ? "ovf-badge-danger" : "ovf-badge-warning"}`}>{STATE_LABELS[item.delivery_state]}</span>
    </div>
    <div className="ovf-mono">{item.operation}</div>

    <dl className="ovf-detail-list">
      <div className="ovf-detail"><dt>Created</dt><dd>{formatDate(item.created_at)}</dd></div>
      <div className="ovf-detail"><dt>Duration</dt><dd>{formatDuration(item.media?.duration_seconds)}</dd></div>
      <div className="ovf-detail"><dt>Resolution</dt><dd>{item.media?.width && item.media.height
        ? `${item.media.width} × ${item.media.height}` : "—"}</dd></div>
      <div className="ovf-detail"><dt>Source</dt><dd>{item.source_media?.filename ?? "—"}</dd></div>
      <div className="ovf-detail"><dt>Audio</dt><dd>{audioLabel(item)}</dd></div>
      <div className="ovf-detail"><dt>Render profile</dt><dd>{item.render_profile ?? "—"}</dd></div>
      <div className="ovf-detail"><dt>Size</dt><dd>{video ? formatBytes(video.size_bytes) : "—"}</dd></div>
    </dl>

    {item.delivery_ready && item.media && <p className="ovf-meta" style={{ color: "var(--color-accent-success)" }}>Approved final deliverable</p>}

    {files.length > 0 && <div className="ovf-row" style={{ gap: "var(--space-2)" }}>
      {video?.previewable && <button type="button" className="ovf-button ovf-button-primary ovf-button-sm" disabled={busy} onClick={onPreview}>
        {action === `preview:${item.job_id}` ? "Preparing preview…" : "Preview video"}
      </button>}
      {video?.downloadable && <button type="button" className="ovf-button ovf-button-secondary ovf-button-sm" disabled={busy}
        onClick={() => onDownload(video)}>
        {action === `artifact:${item.job_id}:${video.id}` ? "Downloading…" : "Download MP4"}
      </button>}
      {files.filter((artifact) => artifact.kind === "audio").map((artifact) =>
        <button type="button" key={artifact.id} className="ovf-button ovf-button-secondary ovf-button-sm" disabled={busy}
          onClick={() => onDownload(artifact)}>
          {action === `artifact:${item.job_id}:${artifact.id}`
            ? "Downloading…" : `Download ${artifact.filename}`}
        </button>)}
      {files.filter((artifact) => artifact.kind === "subtitles").map((artifact) =>
        <button type="button" key={artifact.id} className="ovf-button ovf-button-secondary ovf-button-sm" disabled={busy}
          onClick={() => onDownload(artifact)}>
          {action === `artifact:${item.job_id}:${artifact.id}`
            ? "Downloading…" : `Download ${artifact.filename.split(".").pop()?.toUpperCase() ?? artifact.filename}`}
        </button>)}
      {item.can_package && <button type="button" className="ovf-button ovf-button-secondary ovf-button-sm" disabled={busy} onClick={onPackage}>
        {action === `package:${item.job_id}` ? "Building package…" : "Download complete package (ZIP)"}
      </button>}
    </div>}

    {preview && <div className="ovf-media-preview">
      <video controls preload="metadata" src={preview.src} aria-label={`Preview of ${item.product_name}`}>
        {preview.track && <track kind="subtitles" default srcLang="en" label="Narration"
          src={preview.track} />}
        Your browser cannot play this video.
      </video>
      <button type="button" className="ovf-button ovf-button-ghost ovf-button-sm" onClick={onClosePreview}>Close preview</button>
    </div>}

    <button type="button" className="ovf-button ovf-button-ghost ovf-button-sm" aria-expanded={detailOpen} onClick={onToggleDetail}>
      {detailOpen ? "Hide artifact details" : "View artifact details"}
    </button>
    {detailOpen && <ArtifactDetails item={item} onDownload={onDownload} busy={busy} action={action} />}

    {item.delivery_state === "awaiting_review" && <p className="ovf-meta">
      Review access only: this file is not approved and is not offered in a package.
    </p>}
    {item.delivery_state === "processing" && <p className="ovf-meta">
      This output is still being generated; downloads become available when it finishes.
    </p>}
  </article>;
}

function ArtifactDetails({ item, onDownload, busy, action }: {
  item: Deliverable;
  onDownload: (artifact: DeliverableArtifact) => void;
  busy: boolean;
  action: string;
}) {
  const generation = item.narration;
  return <div className="deliverable-details">
    <table aria-label="Artifacts">
      <thead>
        <tr><th>Job</th><th>File</th><th>Type</th><th>Size</th><th>SHA-256</th><th>Action</th></tr>
      </thead>
      <tbody>
        {item.artifacts.map((artifact) => <tr key={artifact.id}>
          <td><code>{item.job_id}</code></td>
          <td>{artifact.filename}{artifact.is_primary && <> <strong>(primary)</strong></>}</td>
          <td>{KIND_LABELS[artifact.kind] ?? artifact.kind}</td>
          <td>{formatBytes(artifact.size_bytes)}</td>
          <td title={artifact.sha256}><code>{shortHash(artifact.sha256)}</code></td>
          <td>
            {artifact.downloadable
              ? <button className="secondary" disabled={busy}
                onClick={() => onDownload(artifact)}>
                {action === `artifact:${item.job_id}:${artifact.id}` ? "Downloading…" : "Download"}
              </button>
              : <span>Not available</span>}
          </td>
        </tr>)}
      </tbody>
    </table>
    <dl className="job-result">
      <div><dt>Job ID</dt><dd>{item.job_id}</dd></div>
      <div><dt>Narration ID</dt><dd>{item.narration_id ?? "—"}</dd></div>
      <div><dt>Workflow status</dt><dd>{item.workflow_status}</dd></div>
      <div><dt>Review</dt><dd>{item.review
        ? `${item.review.decision} by ${item.review.actor}` : "no recorded decision"}</dd></div>
    </dl>
    {generation && <dl className="job-result">
      <div><dt>Speech provider</dt><dd>{generation.provider ?? "—"}
        {generation.is_legacy_engine && <span className="muted"> (legacy engine)</span>}</dd></div>
      <div><dt>Voice</dt><dd>{generation.voice ?? "—"}</dd></div>
      <div><dt>Model</dt><dd>{generation.model ?? "—"}</dd></div>
      <div><dt>Script revision</dt><dd>{generation.approved_revision ?? generation.revision ?? "—"}</dd></div>
    </dl>}
  </div>;
}

/** Test seam: the same predicate the UI uses to decide it can show an error. */
export function isAuthorizationFailure(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 401 || error.status === 403 || error.status === 404);
}
