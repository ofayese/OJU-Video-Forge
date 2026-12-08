import { useState } from "react";
import { useProjectMedia } from "../hooks/useProjectMedia";
import { useWorkspace } from "../workspace-context";
import { Badge, Button, EmptyState, ErrorNotice, Panel, SegmentedControl, VideoIcon, MicIcon } from "../components";
import { NarrationWorkspace } from "../NarrationWorkspace";

type StudioTab = "source" | "script" | "voice" | "review";

/**
 * Narration Studio frame. It owns source selection and the tab that frames the
 * long narration form; all safety-relevant behaviour (evidence review, script
 * approval, render gating) stays inside NarrationWorkspace, which is reused
 * unchanged so the human approval boundary cannot drift.
 */
export function NarrationStudio({ projectId, token, notify }: {
  projectId: string;
  token: string;
  notify?: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}) {
  const ctx = useWorkspace();
  const media = useProjectMedia(projectId, token);
  const [tab, setTab] = useState<StudioTab>("source");
  const [sourceId, setSourceId] = useState("");
  const [narrationId, setNarrationId] = useState("");

  const selected = media.videos.find((asset) => asset.id === sourceId);

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Narration Studio</p>
        <h2>Narrate an existing recording</h2>
        <p className="ovf-lede">Keep the original visuals and add a human-reviewed voiceover. Scripts and the final video each need an explicit approval before they advance.</p>
      </div>
      <div className="ovf-row">
        <Badge variant="warning" dot>Human review required</Badge>
        <Button variant="secondary" onClick={() => ctx.navigate("media")}>Manage media</Button>
      </div>
    </section>

    <Panel title="Source" subtitle="Choose the recording to narrate" padding="md">
      {media.loading ? <p role="status" className="ovf-muted">Loading media…</p> : null}
      {media.error ? <ErrorNotice title="Couldn't load this project's media" error={media.error} onRetry={media.refresh} /> : null}
      {!media.loading && !media.error && media.videos.length === 0 ? (
        <EmptyState icon={<VideoIcon size={36} />} title="No videos to narrate"
          description="Import a recording in the Media Library first, then come back to add narration."
          action={<Button onClick={() => ctx.navigate("media")}>Open Media Library</Button>} />
      ) : null}
      {media.videos.length > 0 ? <div className="ovf-row">
        <label className="ovf-label" htmlFor="narration-source">Source video</label>
        <select id="narration-source" className="ovf-select" style={{ maxWidth: 420 }} value={sourceId}
          onChange={(event) => { setSourceId(event.target.value); setNarrationId(""); setTab(event.target.value ? "script" : "source"); }}>
          <option value="">Select an uploaded video</option>
          {media.videos.map((asset) => <option key={asset.id} value={asset.id}>{asset.filename}</option>)}
        </select>
        {selected && <Badge variant="info">{selected.content_type}</Badge>}
      </div> : null}
    </Panel>

    {sourceId ? <div className="ovf-stack">
      <SegmentedControl label="Narration steps" value={tab} onChange={setTab} options={[
        { value: "source", label: "Source" },
        { value: "script", label: "Script & analysis" },
        { value: "voice", label: "Voice & delivery" },
        { value: "review", label: "Review & approval" },
      ]} />
      <div className="ovf-notice ovf-notice-info">
        <MicIcon size={16} />
        <span>
          {tab === "script" && "Analysis and script editing happen below. Only a human reviewer can approve a script."}
          {tab === "voice" && "Voice selection and delivery settings live in the same workflow; render is gated on an approved script."}
          {tab === "review" && "Procedure evidence, script approval and the final video are three separate human decisions. Nothing here is auto-approved."}
          {tab === "source" && "The selected source and its evidence are shown in the workflow below."}
        </span>
      </div>
      <NarrationWorkspace key={`${sourceId}-${narrationId}`} projectId={projectId} token={token} media={media.media}
        narrationId={narrationId} onActivate={() => { setNarrationId(""); notify?.({ title: "Narration workflow reset", variant: "info" }); }} />
    </div> : <Panel padding="md">
      <p className="ovf-meta">Select a source video above to open the narration workflow.</p>
    </Panel>}
  </div>;
}
