import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../../api/client";
import type { NarrationListing, Project } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import {
  Badge, Button, Card, EmptyState, Panel, FolderOpenIcon, FilmIcon,
  PlusIcon, SparklesIcon, MicIcon, ClipboardCheckIcon, ServerIcon, ArrowRightIcon,
  CheckCircleIcon, HomeIcon,
} from "../components";

interface ProjectSignal {
  narrations: number;
  pending: number;
  approved: number;
}

function timeAgo(iso?: string): string {
  if (!iso) return "date unavailable";
  const then = new Date(iso).getTime();
  if (!Number.isFinite(then)) return "date unavailable";
  const minutes = Math.floor((Date.now() - then) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days} d ago`;
  return new Date(then).toLocaleDateString();
}

const PENDING_STAGES = new Set(["awaiting_procedure_review", "awaiting_script_approval", "script_approved", "awaiting_review", "script_rejected", "failed"]);

/**
 * Home dashboard. It reads real project and narration state only: no
 * thumbnail, media count or storage figure is invented when the API does not
 * provide one.
 */
export function HomeWorkspace({ token, onCreateProject }: { token: string; onCreateProject: () => void }) {
  const ctx = useWorkspace();
  const [signals, setSignals] = useState<Record<string, ProjectSignal | { error: true }>>({});
  const [loadingSignals, setLoadingSignals] = useState(true);

  useEffect(() => {
    let active = true;
    setLoadingSignals(true);
    const projects = ctx.projects.slice(0, 12);
    void Promise.all(projects.map(async (project) => {
      try {
        const listings = await api.listNarrations(project.id, token);
        return [project.id, summarize(listings)] as const;
      } catch {
        return [project.id, { error: true } as const] as const;
      }
    })).then((entries) => {
      if (!active) return;
      setSignals(Object.fromEntries(entries));
      setLoadingSignals(false);
    });
    return () => { active = false; };
  }, [ctx.projects, token]);

  function summarize(listings: NarrationListing[]): ProjectSignal {
    return {
      narrations: listings.length,
      pending: listings.filter((item) => PENDING_STAGES.has(item.stage)).length,
      approved: listings.filter((item) => item.stage === "awaiting_review" && item.has_approved_script).length,
    };
  }

  const last = ctx.projects.find((project) => project.id === ctx.lastProjectId) ?? ctx.projects[0];
  const totals = useMemo(() => {
    const values = Object.values(signals);
    const ok = values.filter((value): value is ProjectSignal => !("error" in value));
    return {
      pending: ok.reduce((sum, value) => sum + value.pending, 0),
      narrations: ok.reduce((sum, value) => sum + value.narrations, 0),
      awaiting: ok.reduce((sum, value) => sum + value.approved, 0),
    };
  }, [signals]);

  const recent = [...ctx.projects].slice(0, 4);

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Production workspace</p>
        <h2>Good to see you. What are we making today?</h2>
        <p className="ovf-lede">Create, narrate and render training videos entirely on this machine. Every approved output passes a human review before it is released.</p>
      </div>
      <div className="ovf-row">
        <Button variant="secondary" onClick={() => ctx.navigate("projects")} leftIcon={<FolderOpenIcon size={16} />}>Your Workspace</Button>
        <Button onClick={onCreateProject} leftIcon={<PlusIcon size={16} />}>Create a Project</Button>
      </div>
    </section>

    <section className="ovf-grid ovf-grid-stats" aria-label="At a glance">
      <Stat icon={<FolderOpenIcon size={18} />} value={ctx.projects.length} label="Projects" />
      <Stat icon={<MicIcon size={18} />} value={totals.narrations} label="Narrations in progress or done" tone="secondary" />
      <Stat icon={<ClipboardCheckIcon size={18} />} value={totals.pending} label="Items awaiting your action" tone="amber" />
      <Stat icon={<CheckCircleIcon size={18} />} value={totals.awaiting} label="Scripts ready to render" tone="success" />
    </section>

    <div className="ovf-grid ovf-grid-2">
      <Panel title="Continue where you left off" subtitle="Jump back into your most recent project" padding="md">
        {last ? (
          <Card variant="outlined" interactive onClick={() => { ctx.selectProject(last.id); ctx.navigate("timeline"); }} padding="md">
            <div className="ovf-row-nowrap">
              <span className="ovf-stat-icon" aria-hidden="true"><FilmIcon size={18} /></span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="ovf-truncate" style={{ fontWeight: 600 }}>{last.name}</div>
                <div className="ovf-meta">Created {timeAgo(last.created_at)}</div>
              </div>
              <ArrowRightIcon size={16} />
            </div>
          </Card>
        ) : (
          <EmptyState icon={<FolderOpenIcon size={32} />} title="No projects yet" description="Create your first project to upload media, narrate a recording or generate a video."
            action={<Button onClick={onCreateProject}>Create a Project</Button>} />
        )}
        <div className="ovf-stack-sm" style={{ marginTop: "var(--space-4)" }}>
          <p className="ovf-eyebrow">Quick actions</p>
          <div className="ovf-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))" }}>
            <QuickAction icon={<SparklesIcon size={18} />} label="Generate a video" hint="AI prompt to video" onClick={() => ctx.navigate("ai")} />
            <QuickAction icon={<MicIcon size={18} />} label="Narrate a recording" hint="Add narration to existing footage" onClick={() => ctx.navigate("narration")} />
            <QuickAction icon={<FilmIcon size={18} />} label="Edit the timeline" hint="Assemble clips and render" onClick={() => ctx.navigate("timeline")} />
            <QuickAction icon={<ServerIcon size={18} />} label="Check the queue" hint="Renders and jobs" onClick={() => ctx.navigate("queue")} />
          </div>
        </div>
      </Panel>

      <Panel title="Recent projects" subtitle="Open one to continue" padding="md"
        action={<Button variant="ghost" size="sm" onClick={() => ctx.navigate("projects")} rightIcon={<ArrowRightIcon size={14} />}>All projects</Button>}>
        {recent.length === 0 ? (
          <EmptyState icon={<HomeIcon size={32} />} title="Nothing here yet"
            description="Your projects will appear here. Create a project to get started." />
        ) : loadingSignals ? (
          <p role="status" className="ovf-muted">Reading project activity…</p>
        ) : (
          <div className="ovf-stack-sm">
            {recent.map((project) => <ProjectRow key={project.id} project={project} signal={signals[project.id]} />)}
          </div>
        )}
      </Panel>
    </div>

    <Panel title="What needs you" subtitle="Human review is the final gate before delivery" padding="md" collapsible defaultOpen>
      <div className="ovf-notice ovf-notice-info">
        <ClipboardCheckIcon size={18} />
        <div>
          <strong>Nothing is auto-approved.</strong> Procedure evidence, narration scripts and final videos each need a real reviewer. Open the Review Center to see what is waiting.
        </div>
        <Button size="sm" variant="secondary" onClick={() => ctx.navigate("review")}>Open Review Center</Button>
      </div>
    </Panel>
  </div>;
}

function Stat({ icon, value, label, tone = "primary" }: { icon: ReactNode; value: number; label: string; tone?: "primary" | "secondary" | "amber" | "success" }) {
  const background = tone === "secondary" ? "var(--color-accent-secondary-dim)" : tone === "amber" ? "var(--color-accent-amber-dim)" : tone === "success" ? "var(--color-accent-success-dim)" : "var(--color-accent-primary-dim)";
  const color = tone === "secondary" ? "var(--color-accent-secondary)" : tone === "amber" ? "var(--color-accent-amber)" : tone === "success" ? "var(--color-accent-success)" : "var(--color-accent-primary)";
  return <div className="ovf-stat">
    <span className="ovf-stat-icon" style={{ background, color }} aria-hidden="true">{icon}</span>
    <div>
      <div className="ovf-stat-value">{value}</div>
      <div className="ovf-stat-label">{label}</div>
    </div>
  </div>;
}

function QuickAction({ icon, label, hint, onClick }: { icon: ReactNode; label: string; hint: string; onClick: () => void }) {
  return <button type="button" className="ovf-selectable-card" onClick={onClick}>
    <span className="ovf-stat-icon" aria-hidden="true">{icon}</span>
    <span style={{ fontWeight: 600, marginTop: "var(--space-2)" }}>{label}</span>
    <span className="ovf-meta">{hint}</span>
  </button>;
}

function ProjectRow({ project, signal }: { project: Project; signal?: ProjectSignal | { error: true } }) {
  const ctx = useWorkspace();
  const pending = signal && !("error" in signal) ? signal.pending : 0;
  return <Card variant="outlined" interactive padding="sm" onClick={() => { ctx.selectProject(project.id); ctx.navigate("timeline"); }}>
    <div className="ovf-row-nowrap">
      <span className="ovf-stat-icon" aria-hidden="true"><FilmIcon size={16} /></span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="ovf-truncate" style={{ fontWeight: 600 }}>{project.name}</div>
        <div className="ovf-meta">
          {signal === undefined ? "Reading activity…" : "error" in signal ? "Activity unavailable" : `${signal.narrations} narration(s) · ${signal.pending} awaiting action`}
        </div>
      </div>
      {pending > 0 ? <Badge variant="warning" size="sm">{pending} to review</Badge> : <Badge variant="neutral" size="sm">Idle</Badge>}
    </div>
  </Card>;
}
