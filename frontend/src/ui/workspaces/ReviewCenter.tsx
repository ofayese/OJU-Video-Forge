import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { NarrationListing } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import { Badge, Button, EmptyState, ErrorNotice, Panel, statusTone, humanizeStatus, ClipboardCheckIcon, MicIcon } from "../components";

const STAGE_LABELS: Record<string, string> = {
  awaiting_procedure_review: "Procedure evidence needs a human review",
  awaiting_script_approval: "Script needs a human approval",
  script_approved: "Approved script is ready to render",
  awaiting_review: "Final video needs a human review",
  script_rejected: "Script was rejected - needs a revision",
  failed: "Narration failed - review and retry",
};

const ACTION_LABELS: Record<string, string> = {
  awaiting_procedure_review: "Review procedure evidence",
  awaiting_script_approval: "Review and approve script",
  script_approved: "Render approved script",
  awaiting_review: "Review final video",
  script_rejected: "Revise rejected script",
  failed: "Triage failed narration",
};

function needsAction(listing: NarrationListing): boolean {
  return Object.prototype.hasOwnProperty.call(ACTION_LABELS, listing.stage);
}

/**
 * Review Center. A card per narration item, stating the real stage, revision
 * and required action. Selecting an item opens the narration workflow where
 * the actual human decision is made - this screen never approves anything.
 */
export function ReviewCenter({ projectId, token, notify }: {
  projectId: string;
  token: string;
  notify: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}) {
  const ctx = useWorkspace();
  const [listings, setListings] = useState<NarrationListing[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setListings(await api.listNarrations(projectId, token));
    } catch (reason) {
      setListings([]);
      setError(reason);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [projectId, token]);

  const pending = listings.filter(needsAction);
  const others = listings.filter((item) => !needsAction(item));

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Review Center</p>
        <h2>Human approval queue</h2>
        <p className="ovf-lede">A person - not an agent - approves procedure evidence, the narration script and the final video. This page keeps those decisions visible.</p>
      </div>
      <div className="ovf-row">
        <Button variant="secondary" onClick={load} disabled={loading}>Refresh</Button>
      </div>
    </section>

    {error ? <ErrorNotice title="Couldn't load the review queue" error={error} onRetry={load} /> : null}
    {loading ? <p role="status" className="ovf-muted">Loading review items…</p> : null}

    {!loading && !error && listings.length === 0 ? (
      <EmptyState icon={<ClipboardCheckIcon size={44} />} title="Nothing to review yet"
        description="Start a narration in the Narration Studio; items that need a review will appear here."
        action={<Button onClick={() => ctx.navigate("narration")}>Open Narration Studio</Button>} />
    ) : null}

    {!loading && listings.length > 0 ? <div className="ovf-stack">
      <Panel title="Awaiting your action" subtitle={`${pending.length} item(s)`} padding="md">
        {pending.length === 0 ? <p className="ovf-meta">No items are waiting on a reviewer right now.</p> : (
          <div className="ovf-card-grid">
            {pending.map((listing) => <ReviewCard key={listing.id} listing={listing} onOpen={() => {
              ctx.navigate("narration");
              notify({ title: "Opening narration workspace", message: `Find the source ${listing.media_filename ?? listing.id} in the work queue.`, variant: "info" });
            }} />)}
          </div>
        )}
      </Panel>
      {others.length > 0 ? <Panel title="In progress or complete" subtitle={`${others.length} item(s)`} padding="md" collapsible defaultOpen={false}>
        <div className="ovf-card-grid">
          {others.map((listing) => <ReviewCard key={listing.id} listing={listing} />)}
        </div>
      </Panel> : null}
    </div> : null}
  </div>;
}

function ReviewCard({ listing, onOpen }: { listing: NarrationListing; onOpen?: () => void }) {
  const pending = needsAction(listing);
  return <article className="ovf-card ovf-card-pad-md" style={{ display: "flex", flexDirection: "column", gap: "var(--space-2)" }}>
    <div className="ovf-between" style={{ alignItems: "flex-start" }}>
      <div style={{ minWidth: 0 }}>
        <div className="ovf-truncate" style={{ fontWeight: 600, color: "var(--color-text-primary)" }}>{listing.media_filename ?? listing.id}</div>
        <div className="ovf-meta">Narration {listing.id.slice(0, 8)}</div>
      </div>
      <Badge variant={statusTone(listing.stage)} size="sm" dot>{humanizeStatus(listing.stage)}</Badge>
    </div>
    <p style={{ fontSize: "var(--font-size-sm)", color: "var(--color-text-secondary)" }}>{STAGE_LABELS[listing.stage] ?? "In progress"}</p>
    <dl className="ovf-detail-list">
      <div className="ovf-detail"><dt>Revision</dt><dd>{listing.revision}</dd></div>
      <div className="ovf-detail"><dt>Approved script</dt><dd>{listing.has_approved_script ? `r${listing.approved_revision ?? "—"}` : "Not approved"}</dd></div>
      <div className="ovf-detail"><dt>Render profile</dt><dd>{listing.render_profile}</dd></div>
    </dl>
    {listing.error ? <p className="ovf-notice ovf-notice-danger" role="alert">{listing.error}</p> : null}
    {pending && onOpen ? <Button size="sm" variant="secondary" onClick={onOpen} leftIcon={<MicIcon size={14} />}>{ACTION_LABELS[listing.stage] ?? "Open narration"}</Button> : null}
  </article>;
}
