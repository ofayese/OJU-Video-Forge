import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../../api/client";
import { artifactReady, buildRenderInput, moveClip } from "../../api/timeline";
import { MemoryArtifact } from "../../api/memoryArtifact";
import type { MediaAsset, TimelineClip, TimelineOverlay, VideoJob } from "../../api/types";
import { useProjectMedia } from "../hooks/useProjectMedia";
import { useWorkspace } from "../workspace-context";
import { isDirtyVeto } from "../shell/leave-guard";
import type { TimelineDraft } from "../workspace-context";
import {
  Badge, Button, EmptyState, ErrorNotice, IconButton, Input, Panel,
  VideoIcon, FilmIcon, MusicIcon, PlusIcon, ScissorsIcon, ArrowLeftIcon, ArrowRightIcon,
  TrashIcon, PlayIcon, DownloadIcon, LayersIcon,
} from "../components";

const ACTIVE = new Set(["queued", "dispatch_pending", "running", "verifying"]);
const MAX_CLIPS = 16;
const MAX_MS = 120000;
const errorText = (error: unknown) => (error instanceof Error ? error.message : "Request failed.");

export function emptyOverlay(): TimelineOverlay {
  return { text: "", start_ms: 0, end_ms: 1000 };
}

/** Total duration in milliseconds of the ordered clip list. */
export function timelineDuration(clips: TimelineClip[]): number {
  return clips.reduce((total, clip) => total + Math.max(0, clip.out_ms - clip.in_ms), 0);
}

export function formatMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const total = Math.round(ms / 100) / 10;
  const minutes = Math.floor(total / 60);
  const rest = (total - minutes * 60).toFixed(1);
  return minutes > 0 ? `${minutes}m ${rest}s` : `${rest}s`;
}

export interface TimelineEditorProps {
  projectId: string;
  token: string;
  onInspector?: (value: { title: string; node: React.ReactNode } | null) => void;
  notify?: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}

/**
 * Timeline editor. The clip list is the real backend model (an ordered list of
 * trimmed clips, not a multitrack NLE); the UI says so and never implies tracks
 * the renderer does not support. Unsaved edits live in the shared workspace
 * draft, so switching workspaces does not discard them.
 */
export function TimelineEditor({ projectId, token, onInspector, notify }: TimelineEditorProps) {
  const ctx = useWorkspace();
  const media = useProjectMedia(projectId, token);
  const [draft, setDraft] = useState<TimelineDraft>(ctx.timelineDraft);
  const [selectedClip, setSelectedClip] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [job, setJob] = useState<VideoJob | null>(null);
  const [jobError, setJobError] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const artifact = useRef(new MemoryArtifact(api));
  const pending = useRef<{ payload: string; key: string } | null>(null);
  const generation = useRef(0);

  // Push edits into the shared draft so navigating away preserves them.
  useEffect(() => { ctx.setTimelineDraft(draft); }, [draft]);
  useEffect(() => () => artifact.current.clear(), []);

  // A leave guard vetoes navigation while unsubmitted clip edits exist; the
  // shell then shows an in-app confirmation dialog (never window.confirm).
  // The guard is registered once and reads the latest dirty flag from a ref, so
  // a context change cannot make a stale cleanup clear a newer guard.
  const dirtyRef = useRef(draft.dirty);
  dirtyRef.current = draft.dirty;
  const registerLeaveGuard = ctx.registerLeaveGuard;
  useEffect(() => {
    registerLeaveGuard(() => isDirtyVeto(!dirtyRef.current));
    return () => registerLeaveGuard(null);
  }, [registerLeaveGuard]);

  useEffect(() => {
    if (!job || !ACTIVE.has(job.status)) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = generation.current;
    const id = job.id;
    async function poll() {
      try {
        const result = await api.getJob(id, token);
        if (!live || attempt !== generation.current) return;
        setJob(result); setJobError("");
        if (ACTIVE.has(result.status)) timer = setTimeout(() => void poll(), 3000);
      } catch (reason) {
        if (!live || attempt !== generation.current) return;
        setJobError(errorText(reason));
        if (reason instanceof ApiError && (reason.status === 0 || reason.status === 429 || reason.status >= 500)) {
          timer = setTimeout(() => void poll(), 3000);
        }
      }
    }
    timer = setTimeout(() => void poll(), 3000);
    return () => { live = false; clearTimeout(timer); };
  }, [job?.id, job?.status, token]);

  function patch(next: Partial<TimelineDraft>) {
    setDraft((current) => ({ ...current, ...next, dirty: true }));
  }

  function addClip(asset: MediaAsset) {
    if (draft.clips.length >= MAX_CLIPS) return;
    patch({ clips: [...draft.clips, { media_id: asset.id, in_ms: 0, out_ms: Math.min(5000, MAX_MS) }] });
    setSelectedClip(draft.clips.length);
  }

  function updateClip(index: number, next: Partial<TimelineClip>) {
    patch({ clips: draft.clips.map((clip, i) => (i === index ? { ...clip, ...next } : clip)) });
  }

  function removeClip(index: number) {
    patch({ clips: draft.clips.filter((_, i) => i !== index) });
    setSelectedClip((value) => Math.max(0, Math.min(value, draft.clips.length - 2)));
  }

  const total = timelineDuration(draft.clips);
  const selected = draft.clips[selectedClip];

  useEffect(() => {
    if (!onInspector) return;
    onInspector({
      title: "Timeline properties",
      node: <div className="ovf-stack-sm">
        <div className="ovf-detail-list">
          <div className="ovf-detail"><dt>Clips</dt><dd>{draft.clips.length} / {MAX_CLIPS}</dd></div>
          <div className="ovf-detail"><dt>Duration</dt><dd>{formatMs(total)}</dd></div>
          <div className="ovf-detail"><dt>Output</dt><dd>MP4 · 640 × 360 · 24 fps</dd></div>
          <div className="ovf-detail"><dt>Unsaved</dt><dd>{draft.dirty ? "Yes" : "No"}</dd></div>
        </div>
        {selected ? (
          <div className="ovf-stack-sm">
            <p className="ovf-eyebrow">Selected clip {selectedClip + 1}</p>
            <Input label="In (ms)" type="number" min={0} max={MAX_MS} step={125} value={selected.in_ms}
              onChange={(event) => updateClip(selectedClip, { in_ms: Number(event.target.value) })}
              helperText="Multiples of 125 ms keep the preview frame grid aligned." />
            <Input label="Out (ms)" type="number" min={selected.in_ms + 125} max={MAX_MS} step={125} value={selected.out_ms}
              onChange={(event) => updateClip(selectedClip, { out_ms: Number(event.target.value) })} />
          </div>
        ) : <p className="ovf-meta">Select a clip on the timeline to edit its trim points.</p>}
        <div className="ovf-notice">
          <LayersIcon size={16} />
          <span>This editor renders one ordered video track plus optional audio, title and captions — the constraints of the existing render engine.</span>
        </div>
      </div>,
    });
  }, [onInspector, draft.clips.length, draft.dirty, total, selected, selectedClip]);

  useEffect(() => () => onInspector?.(null), [onInspector]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    let input;
    try {
      input = buildRenderInput(draft.clips, draft.title, draft.captions,
        draft.audioId ? { media_id: draft.audioId, in_ms: draft.audioIn, volume_percent: draft.volume } : undefined);
    } catch (reason) {
      setError(errorText(reason));
      return;
    }
    const payload = JSON.stringify(input);
    if (pending.current?.payload !== payload) pending.current = { payload, key: crypto.randomUUID() };
    setBusy(true); setError(""); setJobError(""); setPreviewUrl(""); artifact.current.clear();
    const attempt = ++generation.current;
    try {
      const result = await api.createRenderJob(projectId, input, pending.current.key, token);
      if (attempt === generation.current) {
        setJob(result); pending.current = null;
        setDraft((current) => ({ ...current, dirty: false }));
        notify?.({ title: "Render queued", message: `Job ${result.id.slice(0, 8)} submitted`, variant: "success" });
      }
    } catch (reason) {
      if (attempt === generation.current) {
        setError(errorText(reason));
        if (reason instanceof ApiError && reason.status >= 400 && reason.status < 500) pending.current = null;
      }
    } finally {
      if (attempt === generation.current) setBusy(false);
    }
  }

  async function loadPreview() {
    if (!job) return;
    setJobError("");
    try {
      const url = await artifact.current.load(job.id, token);
      if (url) setPreviewUrl(url);
    } catch (reason) {
      setJobError(errorText(reason));
    }
  }

  const ready = job ? artifactReady(job.status) : false;

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Timeline Editor</p>
        <h2>Assemble and render</h2>
        <p className="ovf-lede">Order your uploaded clips, trim each one, add an optional title, captions and a soundtrack, then render a preview.</p>
      </div>
      <div className="ovf-row">
        <Badge variant={draft.dirty ? "warning" : "neutral"} dot>{draft.dirty ? "Unsaved edits" : "Draft saved"}</Badge>
        <Button variant="ghost" onClick={() => { setDraft({ ...ctx.timelineDraft, clips: [], title: undefined, captions: [], audioId: "", audioIn: 0, volume: 100, dirty: true }); setSelectedClip(0); }}>Clear timeline</Button>
      </div>
    </section>

    <div className="ovf-grid" style={{ gridTemplateColumns: "minmax(220px, 260px) minmax(0, 1fr)", alignItems: "start" }}>
      <Panel title="Media bin" subtitle="Videos you can add" padding="sm">
        {media.loading ? <p className="ovf-muted" role="status">Loading media…</p> : null}
        {media.error ? <ErrorNotice title="Couldn't load media" error={media.error} onRetry={media.refresh} /> : null}
        {!media.loading && !media.error && media.videos.length === 0 ? (
          <EmptyState title="No videos yet" description="Upload a recording in the Media Library, then return here."
            action={<Button size="sm" variant="secondary" onClick={() => ctx.navigate("media")}>Open Media Library</Button>} />
        ) : null}
        <div className="ovf-stack-sm">
          {media.videos.map((asset) => (
            <div key={asset.id} className="ovf-row-nowrap" style={{ padding: "var(--space-2)", borderRadius: "var(--radius-md)", background: "var(--color-bg-tertiary)" }}>
              <VideoIcon size={16} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="ovf-truncate" style={{ fontSize: "var(--font-size-xs)" }}>{asset.filename}</div>
              </div>
              <IconButton label={`Add ${asset.filename} to timeline`} icon={<PlusIcon size={14} />} onClick={() => addClip(asset)} disabled={draft.clips.length >= MAX_CLIPS} />
            </div>
          ))}
        </div>
      </Panel>

      <Panel title="Preview & render" subtitle={`${draft.clips.length} clip(s) · ${formatMs(total)} of ${formatMs(MAX_MS)}`} padding="md">
        <form className="ovf-stack" onSubmit={submit}>
          <div className="ovf-media-preview">
            {previewUrl ? <video controls preload="metadata" src={previewUrl} aria-label="Timeline render preview" />
              : <div style={{ textAlign: "center", padding: "var(--space-6)" }}>
                <PlayIcon size={28} />
                <p className="ovf-meta" style={{ marginTop: "var(--space-2)" }}>Preview MP4 · 640 × 360 at 24 fps</p>
              </div>}
          </div>

          <section aria-label="Clip timeline">
            <div className="ovf-between" style={{ marginBottom: "var(--space-2)" }}>
              <p className="ovf-eyebrow">Clip timeline</p>
              <span className="ovf-meta">Up to {MAX_CLIPS} clips · {formatMs(MAX_MS)} max</span>
            </div>
            {draft.clips.length === 0 ? (
              <EmptyState title="Add your first clip" description="Choose a video from the media bin on the left to start the timeline." />
            ) : (
              <div className="clip-track" role="list">
                {draft.clips.map((clip, index) => {
                  const asset = media.media.find((item) => item.id === clip.media_id);
                  return <div key={`${clip.media_id}-${index}`} role="listitem"
                    className={`clip-card${index === selectedClip ? " is-selected" : ""}`}
                    tabIndex={0}
                    aria-current={index === selectedClip ? "true" : undefined}
                    aria-label={`Clip ${index + 1}: ${asset?.filename ?? clip.media_id}`}
                    onClick={() => setSelectedClip(index)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        setSelectedClip(index);
                      }
                    }}>
                    <div className="clip-card-head">
                      <span className="clip-card-title" title={asset?.filename}>{index + 1}. {asset?.filename ?? clip.media_id}</span>
                      <div className="clip-card-actions">
                        <IconButton label={`Move clip ${index + 1} up`} icon={<ArrowLeftIcon size={12} />} size="sm"
                          disabled={index === 0} onClick={(event) => { event.stopPropagation(); patch({ clips: moveClip(draft.clips, index, -1) }); }} />
                        <IconButton label={`Move clip ${index + 1} down`} icon={<ArrowRightIcon size={12} />} size="sm"
                          disabled={index === draft.clips.length - 1} onClick={(event) => { event.stopPropagation(); patch({ clips: moveClip(draft.clips, index, 1) }); }} />
                        <IconButton label={`Remove clip ${index + 1}`} icon={<TrashIcon size={12} />} size="sm" variant="danger"
                          onClick={(event) => { event.stopPropagation(); removeClip(index); }} />
                      </div>
                    </div>
                    <div className="clip-bar">{formatMs(clip.in_ms)} → {formatMs(clip.out_ms)}</div>
                    <div className="clip-time">
                      <input className="ovf-input" type="number" aria-label={`Clip ${index + 1} in milliseconds`} min={0} max={MAX_MS} step={125}
                        value={clip.in_ms} onClick={(event) => event.stopPropagation()}
                        onChange={(event) => updateClip(index, { in_ms: Number(event.target.value) })} />
                      <input className="ovf-input" type="number" aria-label={`Clip ${index + 1} out milliseconds`} min={clip.in_ms + 125} max={MAX_MS} step={125}
                        value={clip.out_ms} onClick={(event) => event.stopPropagation()}
                        onChange={(event) => updateClip(index, { out_ms: Number(event.target.value) })} />
                    </div>
                  </div>;
                })}
              </div>
            )}
          </section>

          <details className="ovf-accordion-item" open={false}>
            <summary className="ovf-accordion-trigger" style={{ cursor: "pointer" }}>Title & captions</summary>
            <div className="ovf-stack-sm" style={{ marginTop: "var(--space-3)" }}>
              <label className="ovf-checkbox">
                <input type="checkbox" checked={Boolean(draft.title)} onChange={(event) => patch({ title: event.target.checked ? emptyOverlay() : undefined })} />
                <span className="ovf-checkbox-box" aria-hidden="true" />
                <span className="ovf-checkbox-copy"><span>Include a title card</span></span>
              </label>
              {draft.title && <OverlayFields value={draft.title} onChange={(value) => patch({ title: value })} label="Title" />}
              <div className="ovf-between">
                <p className="ovf-eyebrow">Captions</p>
                <Button size="sm" variant="secondary" disabled={draft.captions.length >= 100}
                  onClick={() => patch({ captions: [...draft.captions, emptyOverlay()] })}>Add caption</Button>
              </div>
              {draft.captions.map((cue, index) => <div key={index} className="ovf-stack-sm">
                <OverlayFields label={`Caption ${index + 1}`} value={cue}
                  onChange={(value) => patch({ captions: draft.captions.map((item, i) => (i === index ? value : item)) })} />
                <Button size="sm" variant="ghost" onClick={() => patch({ captions: draft.captions.filter((_, i) => i !== index) })}>Remove caption {index + 1}</Button>
              </div>)}
            </div>
          </details>

          <details className="ovf-accordion-item">
            <summary className="ovf-accordion-trigger" style={{ cursor: "pointer" }}>Audio & export options</summary>
            <div className="ovf-stack-sm" style={{ marginTop: "var(--space-3)" }}>
              <label className="ovf-label" htmlFor="timeline-audio"><MusicIcon size={14} /> Optional audio track</label>
              <select id="timeline-audio" className="ovf-select" value={draft.audioId} onChange={(event) => patch({ audioId: event.target.value })}>
                <option value="">No audio track</option>
                {media.audio.map((asset) => <option key={asset.id} value={asset.id}>{asset.filename}</option>)}
              </select>
              {draft.audioId && <div className="ovf-grid ovf-grid-2" style={{ gap: "var(--space-3)" }}>
                <Input label="Audio in (ms)" type="number" min={0} max={MAX_MS} step={1} value={draft.audioIn}
                  onChange={(event) => patch({ audioIn: Number(event.target.value) })} />
                <Input label="Volume (%)" type="number" min={0} max={100} step={1} value={draft.volume}
                  onChange={(event) => patch({ volume: Number(event.target.value) })} />
              </div>}
              <p className="ovf-meta">Output is a preview-profile MP4 (640 × 360, 24 fps). Source audio is omitted unless a track is selected here.</p>
            </div>
          </details>

          {error && <div role="alert" className="ovf-notice ovf-notice-danger"><strong>Render not submitted.</strong><span>{error}</span></div>}

          <div className="ovf-sticky-actions">
            <span className="ovf-meta" style={{ flex: 1 }}>
              {draft.clips.length === 0 ? "Add at least one clip to render." : `${draft.clips.length} clip(s) · ${formatMs(total)}`}
            </span>
            <Button type="submit" size="lg" disabled={!draft.clips.length || busy} isLoading={busy} leftIcon={<ScissorsIcon size={16} />}>
              {busy ? "Submitting…" : "Render Timeline"}
            </Button>
          </div>
        </form>
      </Panel>
    </div>

    <Panel title="Render status" subtitle={job ? `Job ${job.id}` : "No render submitted in this session"} padding="md">
      {jobError && <div role="alert" className="ovf-notice ovf-notice-danger">{jobError}</div>}
      {!job ? <EmptyState icon={<FilmIcon size={32} />} title="Your render queue is clear"
        description="Start a render to see its progress and, once ready, an authorised preview here." /> : <div className="ovf-stack-sm">
        <div className="ovf-row">
          <Badge variant={ACTIVE.has(job.status) ? "info" : ready ? "success" : job.status === "failed" ? "danger" : "neutral"} dot>{job.status.replaceAll("_", " ")}</Badge>
          {ACTIVE.has(job.status) && <span className="ovf-meta" role="status">Refreshing every 3 seconds…</span>}
        </div>
        {job.error && <div role="alert" className="ovf-notice ovf-notice-danger">{job.error}</div>}
        {ready && <Button size="sm" variant="secondary" onClick={loadPreview} leftIcon={<DownloadIcon size={14} />}>Load authorised preview</Button>}
        {previewUrl && <a className="ovf-button ovf-button-secondary ovf-button-sm" href={previewUrl} download="oju-render.mp4" style={{ alignSelf: "flex-start" }}>Download MP4</a>}
      </div>}
    </Panel>
  </div>;
}

function OverlayFields({ value, onChange, label }: { value: TimelineOverlay; onChange: (value: TimelineOverlay) => void; label: string }) {
  return <fieldset>
    <legend>{label}</legend>
    <div className="ovf-stack-sm">
      <Input label="Text" maxLength={200} value={value.text} onChange={(event) => onChange({ ...value, text: event.target.value })} />
      <div className="ovf-grid ovf-grid-2" style={{ gap: "var(--space-3)" }}>
        <Input label="Start (ms)" type="number" min={0} step={1} value={value.start_ms}
          onChange={(event) => onChange({ ...value, start_ms: Number(event.target.value) })} />
        <Input label="End (ms)" type="number" min={value.start_ms + 1} step={1} value={value.end_ms}
          onChange={(event) => onChange({ ...value, end_ms: Number(event.target.value) })} />
      </div>
    </div>
  </fieldset>;
}
