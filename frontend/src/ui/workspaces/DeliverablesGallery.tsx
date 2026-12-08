import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { Deliverable } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import { Button, EmptyState, ErrorNotice, Panel, Badge, AwardIcon, FilmIcon, RefreshIcon } from "../components";
import { ProjectDeliverables } from "../ProjectDeliverables";

/**
 * Finished Creations gallery. Data loading, ticket-based playback and integrity
 * labelled downloads reuse ProjectDeliverables unchanged, so the approved-only
 * rules and artifact checksum statements are preserved. This wrapper adds the
 * gallery framing and an error state that names the failure instead of showing
 * a bare "Not Found".
 */
export function DeliverablesGallery({ projectId, token, notify }: {
  projectId: string;
  token: string;
  notify: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}) {
  const ctx = useWorkspace();
  const [items, setItems] = useState<Deliverable[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const live = useRef(true);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const result = await api.listDeliverables(projectId, token);
      if (live.current) setItems(result.deliverables);
    } catch (reason) {
      if (live.current) { setItems([]); setError(reason); }
    } finally {
      if (live.current) setLoading(false);
    }
  }
  useEffect(() => {
    live.current = true;
    void load();
    return () => { live.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, token]);

  const approved = items.filter((item) => item.delivery_ready);

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Finished Creations</p>
        <h2>Approved deliverables</h2>
        <p className="ovf-lede">Only outputs that a human reviewer approved are listed as final. Each card states the file's real metadata and SHA-256 integrity label.</p>
      </div>
      <div className="ovf-row">
        <Badge variant="success" dot>{approved.length} approved</Badge>
        <Button variant="secondary" onClick={load} disabled={loading} leftIcon={<RefreshIcon size={14} />}>Refresh</Button>
      </div>
    </section>

    {error ? <ErrorNotice title="Couldn't load your deliverables" error={error} onRetry={load}
      technical={`GET /v1/projects/${projectId}/deliverables failed`} /> : null}

    {loading ? <Panel padding="md"><p role="status" className="ovf-muted">Loading deliverables…</p></Panel> : null}

    {!loading && !error && items.length === 0 ? (
      <EmptyState icon={<AwardIcon size={44} />} title="No finished creations yet"
        description="Render something in the Timeline Editor or finish a narration, have a reviewer approve it, and it will appear here."
        action={<div className="ovf-row">
          <Button variant="secondary" onClick={() => ctx.navigate("timeline")} leftIcon={<FilmIcon size={14} />}>Open Timeline Editor</Button>
          <Button onClick={() => ctx.navigate("narration")}>Open Narration Studio</Button>
        </div>} />
    ) : null}

    {!loading && !error && items.length > 0 ? <DeliverablesPanel projectId={projectId} token={token} onNotify={notify} /> : null}

    {!loading && items.length > 0 ? <Panel title="Delivery integrity" subtitle="How approved files are protected" padding="md" collapsible defaultOpen={false}>
      <ul className="ovf-stack-sm" style={{ paddingLeft: "var(--space-5)", color: "var(--color-text-secondary)", fontSize: "var(--font-size-sm)" }}>
        <li>Downloads are the exact stored artifacts; the server re-checks the SHA-256 before sending.</li>
        <li>Preview playback uses a short-lived, artifact-bound ticket - your session token never appears in a URL.</li>
        <li>Only a human reviewer's approval makes an output final; nothing is auto-approved.</li>
      </ul>
    </Panel> : null}
  </div>;
}

/**
 * The richer deliverable section. Reusing the tested ProjectDeliverables
 * component preserves its approved-only rules, ticket playback and SHA-256
 * statements; this wrapper only supplies the gallery framing and load state.
 */
function DeliverablesPanel({ projectId, token }: { projectId: string; token: string; onNotify: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void }) {
  return <ProjectDeliverables projectId={projectId} token={token} />;
}
