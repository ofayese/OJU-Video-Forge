import { useState, useMemo, useEffect } from "react";
import { api } from "../../api/client";
import type { MediaAsset } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import {
  Button, Panel, Badge, IconButton, SegmentedControl, EmptyState, ErrorNotice, errorDetails,
  FileDropZone, VideoIcon, ImageIcon, MusicIcon, UploadIcon, PlayIcon, SearchIcon, FilmIcon,
} from "../components";

const ACCEPTED = ".mp4,.mov,.mkv,.webm,.wav,.mp3";

function isVideo(asset: MediaAsset) { return asset.content_type.startsWith("video/"); }
function isAudio(asset: MediaAsset) { return asset.content_type.startsWith("audio/"); }

/**
 * Project media library. Uploads are sequential; each asset is a real row from
 * the API with its server-computed SHA-256, size and content type.
 */
export function MediaLibraryWorkspace({ projectId, projectName, token }: { projectId: string; projectName: string; token: string }) {
  const ctx = useWorkspace();
  const [assets, setAssets] = useState<MediaAsset[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<"all" | "video" | "audio">("all");
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
  const [selectedId, setSelectedId] = useState<string>("");

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setAssets(await api.listMedia(projectId, token));
    } catch (reason) {
      setAssets([]);
      setError(reason);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [projectId, token]);

  async function upload(files: FileList) {
    const file = files[0];
    if (!file) return;
    setUploading(true); setUploadError("");
    try {
      const asset = await api.uploadMedia(projectId, file, token);
      setAssets((items) => [...items.filter((item) => item.id !== asset.id), asset]);
      setSelectedId(asset.id);
    } catch (reason) {
      setUploadError(errorDetails(reason).message);
    } finally {
      setUploading(false);
    }
  }

  const filteredAssets = useMemo(() => assets
    .filter((asset) => (typeFilter === "all" || (typeFilter === "video" ? isVideo(asset) : isAudio(asset))))
    .filter((asset) => !searchQuery || asset.filename.toLowerCase().includes(searchQuery.toLowerCase())), [assets, searchQuery, typeFilter]);

  const videoCount = assets.filter(isVideo).length;
  const audioCount = assets.filter(isAudio).length;
  const selected = assets.find((asset) => asset.id === selectedId);

  return (
    <div className="ovf-stack">
      <section className="ovf-page-head">
        <div>
          <p className="ovf-eyebrow">Media Library</p>
          <h2>Source media</h2>
          <p className="ovf-lede">{assets.length} file{assets.length === 1 ? "" : "s"} in <strong>{projectName}</strong>. Upload recordings here, then narrate or edit them in the Timeline.</p>
        </div>
        <div className="ovf-row">
          <Button variant="secondary" onClick={() => void load()} disabled={loading || uploading}>Sync Media</Button>
        </div>
      </section>

      <Panel title="Import media" subtitle="Videos are required for narration and timeline editing; audio can be used as a soundtrack." padding="md">
        <FileDropZone accept={ACCEPTED} disabled={uploading} onFiles={(files) => void upload(files)}
          label={uploading ? "Uploading…" : "Choose a file or drop it here"}
          description="MP4, MOV, MKV, WebM, WAV or MP3. One file at a time; the server checks and stores it privately." />
        {uploadError && <p role="alert" className="ovf-notice ovf-notice-danger" style={{ marginTop: "var(--space-3)" }}>{uploadError}</p>}
      </Panel>

      {error ? <ErrorNotice title="Couldn't load this project's media" error={error} onRetry={load} /> : null}

      <Panel padding="sm">
        <div className="ovf-between" style={{ flexWrap: "wrap", gap: "var(--space-3)" }}>
          <SegmentedControl label="Media type" value={typeFilter} onChange={(value) => setTypeFilter(value)}
            options={[
              { value: "all", label: `All (${assets.length})` },
              { value: "video", label: `Video (${videoCount})` },
              { value: "audio", label: `Audio (${audioCount})` },
            ]} />
          <div className="ovf-row" style={{ gap: "var(--space-2)" }}>
            <div className="ovf-input-wrap" style={{ width: 240 }}>
              <span className="ovf-input-affix start" aria-hidden="true"><SearchIcon size={14} /></span>
              <input className="ovf-input has-start" placeholder="Search files" aria-label="Search media" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} />
            </div>
            <SegmentedControl label="Layout" size="sm" value={viewMode} onChange={setViewMode}
              options={[{ value: "grid", label: "Grid" }, { value: "list", label: "List" }]} />
          </div>
        </div>
      </Panel>

      {loading ? <p role="status" className="ovf-muted">Loading media…</p> : null}

      {!loading && !error && assets.length === 0 ? (
        <EmptyState icon={<FilmIcon size={44} />} title="Your media library is ready"
          description="Import a recording to begin. Once uploaded, you can narrate it or add it to the timeline." />
      ) : null}

      {!loading && assets.length > 0 && filteredAssets.length === 0 ? (
        <EmptyState title="No media matches this view" description="Try another type or clear the search."
          action={<Button variant="secondary" onClick={() => { setSearchQuery(""); setTypeFilter("all"); }}>Clear filters</Button>} />
      ) : null}

      {filteredAssets.length > 0 && viewMode === "grid" ? (
        <div className="ovf-card-grid">
          {filteredAssets.map((asset) => <MediaCard key={asset.id} asset={asset} selected={asset.id === selectedId}
            onSelect={() => setSelectedId(asset.id)} onUse={() => ctx.navigate("timeline")} />)}
        </div>
      ) : null}

      {filteredAssets.length > 0 && viewMode === "list" ? (
        <Panel padding="none">
          <table className="ovf-table" aria-label="Media files">
            <thead><tr><th>File</th><th>Type</th><th>Size</th><th>SHA-256</th><th style={{ textAlign: "right" }}>Use</th></tr></thead>
            <tbody>
              {filteredAssets.map((asset) => <tr key={asset.id}>
                <td><span style={{ color: "var(--color-text-primary)", fontWeight: 600 }}>{asset.filename}</span></td>
                <td><Badge size="sm" variant={isVideo(asset) ? "info" : "success"}>{isVideo(asset) ? "Video" : "Audio"}</Badge></td>
                <td>{formatBytes(asset.size_bytes)}</td>
                <td className="ovf-mono">{asset.sha256.slice(0, 12)}…</td>
                <td style={{ textAlign: "right" }}>
                  <Button size="sm" variant="secondary" onClick={() => { setSelectedId(asset.id); if (isVideo(asset)) ctx.navigate("timeline"); else ctx.navigate("ai"); }}>
                    {isVideo(asset) ? "Edit timeline" : "Use in project"}
                  </Button>
                </td>
              </tr>)}
            </tbody>
          </table>
        </Panel>
      ) : null}

      {selected ? <p className="ovf-meta" role="status">Selected: {selected.filename} · {selected.content_type} · {formatBytes(selected.size_bytes)}</p> : null}
    </div>
  );
}

function MediaCard({ asset, selected, onSelect, onUse }: { asset: MediaAsset; selected: boolean; onSelect: () => void; onUse: () => void }) {
  const video = isVideo(asset);
  const audio = isAudio(asset);
  return (
    <div className={`ovf-card ovf-card-outlined ovf-card-pad-md${selected ? " is-interactive" : ""}`} style={selected ? { borderColor: "var(--color-accent-primary)" } : undefined}>
      <div className="ovf-media-preview" style={{ marginBottom: "var(--space-3)" }} aria-hidden="true">
        {video ? <VideoIcon size={36} /> : audio ? <MusicIcon size={36} /> : <ImageIcon size={36} />}
      </div>
      <div className="ovf-between">
        <div style={{ minWidth: 0 }}>
          <div className="ovf-truncate" style={{ fontWeight: 600, color: "var(--color-text-primary)" }}>{asset.filename}</div>
          <div className="ovf-meta">{formatBytes(asset.size_bytes)} · {asset.content_type}</div>
        </div>
        <Badge size="sm" variant={video ? "info" : "success"}>{video ? "Video" : audio ? "Audio" : "File"}</Badge>
      </div>
      <div className="ovf-mono" style={{ marginTop: "var(--space-2)" }}>SHA-256 {asset.sha256.slice(0, 16)}…</div>
      <div className="ovf-row" style={{ marginTop: "var(--space-3)", gap: "var(--space-2)" }}>
        {video && <Button size="sm" variant="primary" leftIcon={<PlayIcon size={14} />} onClick={onUse}>Edit timeline</Button>}
        {!video && <Button size="sm" variant="secondary" onClick={onUse}>Use in project</Button>}
        <IconButton label={`Select ${asset.filename}`} icon={<UploadIcon size={14} />} onClick={onSelect} />
      </div>
    </div>
  );
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}