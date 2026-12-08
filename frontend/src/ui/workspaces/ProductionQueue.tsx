import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { Deliverable } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import {
  Badge, Button, EmptyState, ErrorNotice, Panel, statusTone, humanizeStatus,
  ServerIcon, RefreshIcon, ClipboardCheckIcon, FilmIcon,
} from "../components";

/**
 * Production Queue. The backend exposes job state through the deliverables
 * listing (which carries every delivery-eligible job) and per-job status; the
 * queue reads those real records. It never invents queue positions or
 * percentages, and cancellation is attempted only on API confirmation.
 */
export function ProductionQueue({ projectId, token, notify }: {
  projectId: string;
  token: string;
  notify: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}) {
  const ctx = useWorkspace();
  const [items, setItems] = useState<Deliverable[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState("");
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

  async function cancel(jobId: string) {
    setBusyId(jobId);
    try {
      await api.cancelJob(jobId, token);
      notify({ title: "Cancellation requested", message: `Job ${jobId.slice(0, 8)}`, variant: "warning" });
      await load();
    } catch (reason) {
      notify({ title: "Couldn't cancel the job", message: reason instanceof Error ? reason.message : "Request failed", variant: "danger" });
    } finally {
      setBusyId("");
    }
  }

  const active = items.filter((item) => ["queued", "dispatch_pending", "running", "verifying", "submitted_to_comfyui"].includes(item.workflow_status));
  const awaiting = items.filter((item) => item.workflow_status === "awaiting_review");
  const completed = items.filter((item) => item.workflow_status === "approved" || item.delivery_state === "approved");
  const failed = items.filter((item) => ["failed", "rejected", "cancelled"].includes(item.workflow_status));

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Production Queue</p>
        <h2>Jobs & renders</h2>
        <p className="ovf-lede">Every render, generation and narration takes its turn here. The queue only shows statuses the backend reports.</p>
      </div>
      <div className="ovf-row">
        <Button variant="secondary" onClick={load} disabled={loading} leftIcon={<RefreshIcon size={14} />}>Refresh</Button>
      </div>
    </section>

    <div className="ovf-grid ovf-grid-stats">
      <QueueStat label="In progress" value={active.length} tone="info" />
      <QueueStat label="Awaiting review" value={awaiting.length} tone="warning" />
      <QueueStat label="Completed" value={completed.length} tone="success" />
      <QueueStat label="Failed / cancelled" value={failed.length} tone="danger" />
    </div>

    {error ? <ErrorNotice title="Couldn't load the production queue" error={error} onRetry={load} /> : null}

    {loading && !items.length ? <p role="status" className="ovf-muted">Loading jobs…</p> : null}

    {!loading && !error && items.length === 0 ? (
      <EmptyState icon={<ServerIcon size={44} />} title="Your render queue is clear"
        description="Start a render in the Timeline Editor or a generation in the AI Studio to see it here."
        action={<div className="ovf-row">
          <Button variant="secondary" onClick={() => ctx.navigate("timeline")} leftIcon={<FilmIcon size={14} />}>Open Timeline Editor</Button>
          <Button onClick={() => ctx.navigate("ai")}>Open AI Video Studio</Button>
        </div>} />
    ) : null}

    {items.length > 0 ? <Panel padding="none">
      <table className="ovf-table" aria-label="Queue jobs">
        <thead><tr><th>Product</th><th>Operation</th><th>Status</th><th>Review</th><th style={{ textAlign: "right" }}>Action</th></tr></thead>
        <tbody>
          {items.map((item) => {
            const cancellable = ["queued", "dispatch_pending", "running", "cancel_requested", "submitted_to_comfyui"].includes(item.workflow_status);
            return <tr key={item.job_id}>
              <td><span style={{ color: "var(--color-text-primary)", fontWeight: 600 }}>{item.product_name}</span></td>
              <td className="ovf-mono">{item.operation}</td>
              <td><Badge variant={statusTone(item.workflow_status)} size="sm" dot>{humanizeStatus(item.workflow_status)}</Badge></td>
              <td>{item.delivery_state === "approved" ? <Badge variant="success" size="sm">Approved</Badge>
                : item.delivery_state === "awaiting_review" ? <Badge variant="warning" size="sm">Awaiting review</Badge>
                  : item.delivery_state === "processing" ? <span className="ovf-meta">Processing</span>
                    : <Badge variant={statusTone(item.delivery_state)} size="sm">{humanizeStatus(item.delivery_state)}</Badge>}</td>
              <td style={{ textAlign: "right" }}>
                {cancellable && <Button size="sm" variant="danger" disabled={busyId === item.job_id} isLoading={busyId === item.job_id}
                  onClick={() => void cancel(item.job_id)}>Cancel job</Button>}
                {!cancellable && item.delivery_ready && <Button size="sm" variant="ghost" onClick={() => ctx.navigate("deliverables")}>Open in Finished Creations</Button>}
                {!cancellable && item.delivery_state === "awaiting_review" && <Button size="sm" variant="secondary" onClick={() => ctx.navigate("review")} leftIcon={<ClipboardCheckIcon size={14} />}>Review</Button>}
                {!cancellable && !item.delivery_ready && item.delivery_state !== "awaiting_review" && <span className="ovf-muted">—</span>}
              </td>
            </tr>;
          })}
        </tbody>
      </table>
    </Panel> : null}
  </div>;
}

function QueueStat({ label, value, tone }: { label: string; value: number; tone: "info" | "warning" | "success" | "danger" }) {
  const color = tone === "info" ? "var(--color-accent-primary)" : tone === "warning" ? "var(--color-accent-warning)" : tone === "success" ? "var(--color-accent-success)" : "var(--color-accent-danger)";
  return <div className="ovf-stat">
    <span className="ovf-stat-icon" style={{ background: `color-mix(in srgb, ${color} 16%, transparent)`, color }} aria-hidden="true">
      <span style={{ width: 10, height: 10, borderRadius: "50%", background: "currentColor" }} />
    </span>
    <div>
      <div className="ovf-stat-value">{value}</div>
      <div className="ovf-stat-label">{label}</div>
    </div>
  </div>;
}
