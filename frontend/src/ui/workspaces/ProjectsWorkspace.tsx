import { useMemo, useState } from "react";
import type { Project } from "../../api/types";
import { useWorkspace } from "../workspace-context";
import {
  Button, Card, EmptyState, ErrorNotice, Panel, Badge, SegmentedControl,
  FolderOpenIcon, FilmIcon, PlusIcon, SearchIcon, ClockIcon, ArrowRightIcon, GridIcon, ListIcon,
} from "../components";

type Layout = "grid" | "list";
type Sort = "recent" | "name";

function formatDate(iso?: string): string {
  if (!iso) return "Date unavailable";
  const date = new Date(iso);
  return Number.isFinite(date.getTime()) ? date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "Date unavailable";
}

/**
 * Project library. Only project fields the API supplies are shown: name and
 * creation date. Cards are actions, so the whole card is keyboard reachable.
 */
export function ProjectsWorkspace({ loading, error, onCreateProject, onRefreshProjects }: {
  loading: boolean;
  error: unknown;
  onCreateProject: () => void;
  onRefreshProjects: () => void;
}) {
  const ctx = useWorkspace();
  const [query, setQuery] = useState("");
  const [layout, setLayout] = useState<Layout>("grid");
  const [sort, setSort] = useState<Sort>("recent");

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = ctx.projects.filter((project: Project) => !needle || project.name.toLowerCase().includes(needle));
    return [...filtered].sort((a: Project, b: Project) => {
      if (sort === "name") return a.name.localeCompare(b.name);
      return (b.created_at ?? "").localeCompare(a.created_at ?? "");
    });
  }, [ctx.projects, query, sort]);

  function open(project: Project) {
    ctx.selectProject(project.id);
    ctx.navigate("timeline");
  }

  return <div className="ovf-stack">
    <section className="ovf-page-head">
      <div>
        <p className="ovf-eyebrow">Library</p>
        <h2>Your Workspace</h2>
        <p className="ovf-lede">Every project keeps its media, narrations, renders and reviews together. Open one to continue where you left off.</p>
      </div>
      <div className="ovf-row">
        <Button variant="secondary" onClick={onRefreshProjects} disabled={loading}>Sync Projects</Button>
        <Button onClick={onCreateProject} leftIcon={<PlusIcon size={16} />}>Create a Project</Button>
      </div>
    </section>

    <Panel padding="sm">
      <div className="ovf-between" style={{ flexWrap: "wrap", gap: "var(--space-3)" }}>
        <div className="ovf-input-wrap" style={{ maxWidth: 360, flex: "1 1 220px" }}>
          <span className="ovf-input-affix start" aria-hidden="true"><SearchIcon size={14} /></span>
          <input className="ovf-input has-start" placeholder="Search projects by name" value={query} aria-label="Search projects"
            onChange={(event) => setQuery(event.target.value)} />
        </div>
        <div className="ovf-row" style={{ gap: "var(--space-2)" }}>
          <SegmentedControl label="Sort projects" size="sm" value={sort} onChange={(value) => setSort(value)}
            options={[{ value: "recent", label: "Recent" }, { value: "name", label: "Name" }]} />
          <SegmentedControl label="Layout" size="sm" value={layout} onChange={(value) => setLayout(value)}
            options={[{ value: "grid", label: "Grid", icon: <GridIcon size={14} /> }, { value: "list", label: "List", icon: <ListIcon size={14} /> }]} />
        </div>
      </div>
    </Panel>

    {error ? <ErrorNotice title="Couldn't load your projects" error={error} onRetry={onRefreshProjects} /> : null}

    {loading && !ctx.projects.length ? <p role="status" className="ovf-muted">Loading projects…</p> : null}

    {!loading && !error && ctx.projects.length === 0 ? (
      <EmptyState icon={<FolderOpenIcon size={44} />} title="Your workspace is ready"
        description="Create your first project to upload a recording, narrate a video or generate a clip."
        action={<Button onClick={onCreateProject} leftIcon={<PlusIcon size={16} />}>Create a Project</Button>} />
    ) : null}

    {visible.length > 0 && layout === "grid" ? (
      <div className="ovf-card-grid">
        {visible.map((project) => <ProjectCard key={project.id} project={project} active={project.id === ctx.selectedProjectId} onOpen={() => open(project)} />)}
      </div>
    ) : null}

    {visible.length > 0 && layout === "list" ? (
      <Panel padding="none">
        <table className="ovf-table" aria-label="Projects">
          <thead><tr><th>Project</th><th>Created</th><th>Status</th><th style={{ textAlign: "right" }}>Open</th></tr></thead>
          <tbody>
            {visible.map((project) => <tr key={project.id}>
              <td><span style={{ fontWeight: 600, color: "var(--color-text-primary)" }}>{project.name}</span></td>
              <td>{formatDate(project.created_at)}</td>
              <td>{project.id === ctx.selectedProjectId ? <Badge variant="info" size="sm">Open</Badge> : <Badge variant="neutral" size="sm">Idle</Badge>}</td>
              <td style={{ textAlign: "right" }}>
                <Button size="sm" variant="secondary" onClick={() => open(project)} rightIcon={<ArrowRightIcon size={14} />}>Open</Button>
              </td>
            </tr>)}
          </tbody>
        </table>
      </Panel>
    ) : null}

    {!loading && !error && ctx.projects.length > 0 && visible.length === 0 ? (
      <EmptyState title="No projects match your search" description={`Nothing matched “${query}”. Try a different name.`}
        action={<Button variant="secondary" onClick={() => setQuery("")}>Clear search</Button>} />
    ) : null}
  </div>;
}

function ProjectCard({ project, active, onOpen }: { project: Project; active: boolean; onOpen: () => void }) {
  return <Card variant="outlined" padding="none" className={active ? "is-active" : ""}>
    <button type="button" className="ovf-project-card-open" onClick={onOpen} aria-label={`Open ${project.name}`}>
      <span className="ovf-project-card-thumb" aria-hidden="true"><FilmIcon size={28} /></span>
      <span className="ovf-project-card-copy">
        <span className="ovf-project-card-title">{project.name}</span>
        <span className="ovf-meta"><ClockIcon size={12} /> Created {formatDate(project.created_at)}</span>
      </span>
      <span className="ovf-project-card-action">
        {active ? <Badge variant="info" size="sm">Current</Badge> : <Badge variant="neutral" size="sm">Open</Badge>}
      </span>
    </button>
  </Card>;
}
