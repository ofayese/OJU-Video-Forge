import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../../api/client";
import { artifactReady } from "../../api/timeline";
import { MemoryArtifact } from "../../api/memoryArtifact";
import type { CreateWanGenerationInput, VideoJob } from "../../api/types";
import { useModels } from "../hooks/useModels";
import {
  Accordion, Badge, Button, EmptyState, ErrorNotice, Input, Panel, Select, Textarea,
  SegmentedControl, SparklesIcon, VideoIcon, DownloadIcon,
} from "../components";

const ACTIVE = new Set(["queued", "dispatch_pending", "running", "verifying"]);
const errorText = (error: unknown) => (error instanceof Error ? error.message : "Request failed.");

const ASPECT_RATIOS = [
  { value: "16:9", label: "16:9 · Landscape", width: 512, height: 288 },
  { value: "9:16", label: "9:16 · Portrait", width: 288, height: 512 },
  { value: "1:1", label: "1:1 · Square", width: 384, height: 384 },
  { value: "4:3", label: "4:3 · Standard", width: 480, height: 360 },
];

export interface GenerationSettings {
  prompt: string;
  negativePrompt: string;
  width: number;
  height: number;
  frames: number;
  fps: number;
  seed: number;
}

export function defaultSettings(): GenerationSettings {
  return { prompt: "", negativePrompt: "", width: 512, height: 288, frames: 17, fps: 8, seed: 42 };
}

/** Hook used by the inspector so the AI inspector always shows current values. */
export function useGenerationSettings() {
  return useState<GenerationSettings>(defaultSettings);
}

export function aspectRatioFor(width: number, height: number): string {
  const match = ASPECT_RATIOS.find((ratio) => ratio.width === width && ratio.height === height);
  return match?.value ?? "custom";
}

export function formatFrameRate(fps: number): string {
  return `${fps} fps`;
}

export function estimateSeconds(frames: number, fps: number): number | null {
  if (!fps || !frames) return null;
  return frames / fps;
}

/** A fresh seed from the platform CSPRNG (a seed is arbitrary, not a secret). */
export function randomSeed(): number {
  const values = new Uint32Array(1);
  globalThis.crypto.getRandomValues(values);
  return values[0];
}

export interface AIStudioWorkspaceProps {
  projectId: string;
  token: string;
  onInspector?: (value: { title: string; node: React.ReactNode } | null) => void;
  notify?: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}

/**
 * AI-first generation workspace for Wan 2.2 text-to-video. Availability comes
 * from the API only; an unconfigured model disables Generate with the reason
 * shown, and progress is only reported when the job record reports it.
 */
export function AIStudioWorkspace({ projectId, token, onInspector, notify }: AIStudioWorkspaceProps) {
  const model = useModels(token);
  const [settings, setSettings] = useState<GenerationSettings>(defaultSettings);
  const [job, setJob] = useState<VideoJob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewError, setPreviewError] = useState("");
  const artifact = useRef(new MemoryArtifact(api));
  const pending = useRef<{ payload: string; key: string } | null>(null);
  const generation = useRef(0);

  useEffect(() => () => { artifact.current.clear(); }, []);

  useEffect(() => {
    if (!job || !ACTIVE.has(job.status)) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const id = job.id;
    const attempt = generation.current;
    async function poll() {
      try {
        const result = await api.getJob(id, token);
        if (!live || attempt !== generation.current) return;
        setJob(result);
        if (ACTIVE.has(result.status)) timer = setTimeout(() => void poll(), 3000);
      } catch (reason) {
        if (!live || attempt !== generation.current) return;
        setError(errorText(reason));
        if (reason instanceof ApiError && (reason.status === 0 || reason.status === 429 || reason.status >= 500)) {
          timer = setTimeout(() => void poll(), 3000);
        }
      }
    }
    timer = setTimeout(() => void poll(), 3000);
    return () => { live = false; clearTimeout(timer); };
  }, [job?.id, job?.status, token, setJob]);

  const ratio = aspectRatioFor(settings.width, settings.height);
  const canGenerate = model.ready && settings.prompt.trim().length > 0 && !model.loading && !busy;

  useEffect(() => {
    if (!onInspector) return;
    onInspector({
      title: "Generation settings",
      node: <div className="ovf-stack-sm">
        <div className="ovf-notice ovf-notice-info"><SparklesIcon size={16} /><span>{model.loading ? "Checking model availability…" : model.availabilityNote}</span></div>
        <div className="ovf-detail-list">
          <div className="ovf-detail"><dt>Model</dt><dd>Wan 2.2 TI2V-5B</dd></div>
          <div className="ovf-detail"><dt>Resolution</dt><dd>{settings.width} × {settings.height}</dd></div>
          <div className="ovf-detail"><dt>Frames</dt><dd>{settings.frames}</dd></div>
          <div className="ovf-detail"><dt>Frame rate</dt><dd>{formatFrameRate(settings.fps)}</dd></div>
          <div className="ovf-detail"><dt>Seed</dt><dd>{settings.seed}</dd></div>
          <div className="ovf-detail"><dt>Estimated length</dt><dd>{estimateSeconds(settings.frames, settings.fps)?.toFixed(2) ?? "—"} s</dd></div>
        </div>
        <p className="ovf-meta">Advanced parameters live in the prompt composer's collapsible sections. These values are read-only here.</p>
      </div>,
    });
  }, [onInspector, model.availabilityNote, settings]);

  useEffect(() => () => onInspector?.(null), [onInspector]);

  function patch(next: Partial<GenerationSettings>) {
    setSettings({ ...settings, ...next });
  }

  function chooseRatio(value: string) {
    const match = ASPECT_RATIOS.find((item) => item.value === value);
    if (match) patch({ width: match.width, height: match.height });
  }

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canGenerate) return;
    const input: CreateWanGenerationInput = {
      operation: "wan22_t2v",
      prompt: settings.prompt.trim(),
      negative_prompt: settings.negativePrompt.trim(),
      width: settings.width,
      height: settings.height,
      frames: settings.frames,
      fps: settings.fps,
      seed: settings.seed,
    };
    const payload = JSON.stringify({ ...input, project_id: projectId });
    if (pending.current?.payload !== payload) pending.current = { payload, key: crypto.randomUUID() };
    setBusy(true); setError(""); setPreviewError(""); setPreviewUrl(""); artifact.current.clear();
    const attempt = ++generation.current;
    try {
      const result = await api.createWanGenerationJob(projectId, input, pending.current.key, token);
      if (attempt === generation.current) {
        setJob(result);
        pending.current = null;
        notify?.({ title: "Generation submitted", message: `Job ${result.id.slice(0, 8)} · ${result.status.replaceAll("_", " ")}`, variant: "success" });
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
    setPreviewError("");
    try {
      const projectArtifact = job.project_artifact_id ? { projectId, artifactId: job.project_artifact_id } : undefined;
      const url = await artifact.current.load(job.id, token, projectArtifact);
      if (url) setPreviewUrl(url);
    } catch (reason) {
      setPreviewError(errorText(reason));
    }
  }

  async function cancel() {
    if (!job) return;
    setBusy(true); setError("");
    try {
      const result = await api.cancelJob(job.id, token);
      setJob(result);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  const modelBadge = model.loading ? <Badge variant="neutral" dot>Checking model</Badge>
    : model.ready ? <Badge variant="success" dot>Ready on this backend</Badge>
      : <Badge variant="warning" dot>Not available</Badge>;

  return (
    <div className="ovf-stack">
      <section className="ovf-page-head">
        <div>
          <p className="ovf-eyebrow">AI Video Studio</p>
          <h2>Create a clip from a prompt</h2>
          <p className="ovf-lede">Describe the shot you want. Generation runs locally on this machine and produces a new video — it is not narration of an upload.</p>
        </div>
        <div className="ovf-row">
          {modelBadge}
          <Button variant="secondary" onClick={() => setSettings(defaultSettings())} disabled={busy}>Reset settings</Button>
        </div>
      </section>

      {model.error ? <ErrorNotice title="Couldn't check the generation model" error={model.error} technical="GET /v1/models failed" /> : null}

      <div className="ovf-grid" style={{ gridTemplateColumns: "minmax(0, 1fr)" }}>
        <Panel title="Prompt" subtitle={`Model: Wan 2.2 TI2V-5B · ${model.availabilityNote}`} padding="md">
          <form className="ovf-stack" onSubmit={generate}>
            <div style={{ background: "var(--gradient-prompt)", borderRadius: "var(--radius-lg)", padding: "var(--space-1)" }}>
              <Textarea label="Describe the video" counter maxLength={1000} rows={5} value={settings.prompt}
                placeholder="A slow cinematic dolly through a clean industrial workshop, afternoon light, workers in safety gear, shallow depth of field"
                helperText="Be specific about subject, camera movement, light and style. Up to 1,000 characters."
                onChange={(event) => patch({ prompt: event.target.value })} />
            </div>
            <Accordion allowMultiple items={[
              {
                id: "negative", title: "Negative prompt", subtitle: "What to avoid in the shot",
                content: <Textarea maxLength={1000} rows={2} value={settings.negativePrompt}
                  placeholder="blurry, low quality, distorted hands, text overlays, watermark"
                  onChange={(event) => patch({ negativePrompt: event.target.value })} />,
              },
              {
                id: "output", title: "Output specifications", subtitle: "Aspect ratio, frames and frame rate",
                content: <div className="ovf-stack-sm">
                  <div className="ovf-field">
                    <span className="ovf-label">Aspect ratio</span>
                    <SegmentedControl label="Aspect ratio" value={ratio} onChange={chooseRatio}
                      options={ASPECT_RATIOS.map((item) => ({ value: item.value, label: item.label }))
                        .concat([{ value: "custom", label: "Custom" }])} />
                  </div>
                  <div className="ovf-grid ovf-grid-3" style={{ gap: "var(--space-3)" }}>
                    <Input label="Width (px)" type="number" min={256} max={1280} step={32} value={settings.width}
                      onChange={(event) => patch({ width: Number(event.target.value) })} />
                    <Input label="Height (px)" type="number" min={160} max={720} step={32} value={settings.height}
                      onChange={(event) => patch({ height: Number(event.target.value) })} />
                    <Input label="Frames" type="number" min={17} max={81} step={4} value={settings.frames}
                      onChange={(event) => patch({ frames: Number(event.target.value) })}
                      helperText={`About ${estimateSeconds(settings.frames, settings.fps)?.toFixed(2) ?? "—"} seconds`} />
                  </div>
                  <Select label="Frame rate" value={String(settings.fps)} onChange={(event) => patch({ fps: Number(event.target.value) })}
                    options={[{ value: "8", label: "8 fps" }, { value: "16", label: "16 fps" }, { value: "24", label: "24 fps" }]} />
                </div>,
              },
              {
                id: "repro", title: "Reproducibility", subtitle: "Seed control for repeatable results",
                content: <div className="ovf-grid ovf-grid-2" style={{ gap: "var(--space-3)" }}>
                  <Input label="Seed" type="number" min={0} max={4294967295} value={settings.seed}
                    onChange={(event) => patch({ seed: Number(event.target.value) })}
                    helperText="Same seed and settings reproduce the same starting frame." />
                  <div className="ovf-field">
                    <span className="ovf-label">Quick seed</span>
                    <div className="ovf-row">
                      <Button size="sm" variant="secondary" onClick={() => patch({ seed: randomSeed() })}>Random seed</Button>
                      <Button size="sm" variant="ghost" onClick={() => patch({ seed: 42 })}>Reset to 42</Button>
                    </div>
                  </div>
                </div>,
              },
            ]} />

            {error && <div role="alert" className="ovf-notice ovf-notice-danger"><strong>Generation request failed.</strong><span>{error}</span></div>}

            <div className="ovf-sticky-actions">
              <span className="ovf-meta" style={{ flex: 1 }}>
                {model.loading ? "Checking model availability…"
                  : !model.ready ? `Generate is unavailable: ${model.availabilityNote}.`
                    : !settings.prompt.trim() ? "Write a prompt to enable Generate."
                      : `${settings.width} × ${settings.height} · ${settings.frames} frames · ${formatFrameRate(settings.fps)} · seed ${settings.seed}`}
              </span>
              <Button type="submit" size="lg" disabled={!canGenerate} isLoading={busy} leftIcon={<SparklesIcon size={16} />}>
                {busy ? "Submitting…" : "Generate Video"}
              </Button>
            </div>
          </form>
        </Panel>
      </div>

      <GenerationJob job={job} previewUrl={previewUrl} previewError={previewError} onPreview={loadPreview} onCancel={cancel} busy={busy} />
    </div>
  );
}

function GenerationJob({ job, previewUrl, previewError, onPreview, onCancel, busy }: {
  job: VideoJob | null; previewUrl: string; previewError: string;
  onPreview: () => void; onCancel: () => void; busy: boolean;
}) {
  if (!job) {
    return <Panel title="Generation result" subtitle="Submitted generations appear here with their status" padding="md">
      <EmptyState icon={<VideoIcon size={36} />} title="No generation yet"
        description="Write a prompt above and select Generate Video. The job will appear here with its live status and, when ready, an authorised preview." />
    </Panel>;
  }
  const active = ACTIVE.has(job.status);
  const ready = artifactReady(job.status);
  return <Panel title="Generation result" subtitle={`Job ${job.id}`} padding="md"
    action={<div className="ovf-row">
      <Badge variant={active ? "info" : ready ? "success" : job.status === "failed" ? "danger" : "neutral"} dot>{job.status.replaceAll("_", " ")}</Badge>
      {active && <Button size="sm" variant="danger" onClick={onCancel} disabled={busy}>Cancel job</Button>}
    </div>}>
    <div className="ovf-stack-sm">
      {active && <p role="status" className="ovf-notice ovf-notice-info">Generation is in progress. The status refreshes every 3 seconds; no percentage is shown unless the backend reports one.</p>}
      {job.error && <div role="alert" className="ovf-notice ovf-notice-danger"><strong>Generation failed.</strong><span>{job.error}</span></div>}
      {ready && <div className="ovf-row">
        <Button size="sm" onClick={onPreview} leftIcon={<DownloadIcon size={14} />}>Load authorised preview</Button>
        <span className="ovf-meta">The preview is fetched with your session and never stored on disk.</span>
      </div>}
      {previewError && <div role="alert" className="ovf-notice ovf-notice-danger">{previewError}</div>}
      {previewUrl && (
        <div className="ovf-media-preview" style={{ maxWidth: 720 }}>
          <video controls preload="metadata" src={previewUrl} aria-label="Generated video preview" />
        </div>
      )}
      {ready && previewUrl && <a className="ovf-button ovf-button-secondary ovf-button-sm" href={previewUrl} download="oju-generated.mp4" style={{ alignSelf: "flex-start" }}>Download MP4</a>}
      {job.status === "awaiting_review" && <p className="ovf-meta">Approval of the final video happens in the Review Center. Generation alone does not approve an output.</p>}
    </div>
  </Panel>;
}
