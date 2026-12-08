import type { ReactNode } from "react";
import { useWorkspace, type WorkspaceId } from "../workspace-context";
import { ErrorNotice, EmptyState, FolderOpenIcon, Button } from "../components";
import { HomeWorkspace } from "../workspaces/HomeWorkspace";
import { ProjectsWorkspace } from "../workspaces/ProjectsWorkspace";
import { MediaLibraryWorkspace } from "../workspaces/MediaLibraryWorkspace";
import { AIStudioWorkspace } from "../workspaces/AIStudioWorkspace";
import { NarrationStudio } from "../workspaces/NarrationStudio";
import { TimelineEditor } from "../workspaces/TimelineEditor";
import { ProductionQueue } from "../workspaces/ProductionQueue";
import { ReviewCenter } from "../workspaces/ReviewCenter";
import { DeliverablesGallery } from "../workspaces/DeliverablesGallery";
import { SettingsWorkspace } from "../workspaces/SettingsWorkspace";
import { HelpWorkspace } from "../workspaces/HelpWorkspace";

export interface InspectorContent {
  title: string;
  node: ReactNode;
}

export interface WorkspaceViewProps {
  token: string;
  loadingProjects: boolean;
  projectError: unknown;
  onCreateProject: () => void;
  onRefreshProjects: () => void;
  onInspector: (value: InspectorContent | null) => void;
  notify: (toast: { title: string; message?: string; variant?: "default" | "success" | "warning" | "danger" | "info" }) => void;
}

/** Workspaces that operate on one project and therefore need one selected. */
const PROJECT_SCOPED: ReadonlySet<WorkspaceId> = new Set(["media", "ai", "narration", "timeline", "queue", "review", "deliverables"]);

export function WorkspaceView(props: WorkspaceViewProps) {
  const ctx = useWorkspace();
  const selected = ctx.projects.find((project) => project.id === ctx.selectedProjectId);
  const projectId = ctx.selectedProjectId;

  if (props.projectError && PROJECT_SCOPED.has(ctx.workspace)) {
    return <main className="ovf-main-scroll" id="workspace-main" tabIndex={-1}>
      <ErrorNotice title="Couldn't load your projects" error={props.projectError} onRetry={props.onRefreshProjects} />
    </main>;
  }
  if (PROJECT_SCOPED.has(ctx.workspace) && !selected && !props.loadingProjects) {
    const hasProjects = ctx.projects.length > 0;
    return <main className="ovf-main-scroll" id="workspace-main" tabIndex={-1}>
      <EmptyState icon={<FolderOpenIcon size={40} />} title={hasProjects ? "Choose a project first" : "Create a project to begin"}
        description={hasProjects
          ? "Select a project in your workspace library, or create a new one to start this workflow."
          : "This workflow needs a project. Create one to upload media, narrate a recording or generate a clip."}
        action={hasProjects
          ? <Button onClick={() => ctx.navigate("projects")}>Open Your Workspace</Button>
          : <Button onClick={props.onCreateProject}>Create a Project</Button>} />
    </main>;
  }

  let body: ReactNode;
  switch (ctx.workspace) {
    case "projects":
      body = <ProjectsWorkspace loading={props.loadingProjects} error={props.projectError} onCreateProject={props.onCreateProject} onRefreshProjects={props.onRefreshProjects} />;
      break;
    case "media":
      body = <MediaLibraryWorkspace projectId={projectId} projectName={selected?.name ?? ""} token={props.token} />;
      break;
    case "ai":
      body = <AIStudioWorkspace projectId={projectId} token={props.token} onInspector={props.onInspector} notify={props.notify} />;
      break;
    case "narration":
      body = <NarrationStudio projectId={projectId} token={props.token} notify={props.notify} />;
      break;
    case "timeline":
      body = <TimelineEditor projectId={projectId} token={props.token} onInspector={props.onInspector} notify={props.notify} />;
      break;
    case "queue":
      body = <ProductionQueue projectId={projectId} token={props.token} notify={props.notify} />;
      break;
    case "review":
      body = <ReviewCenter projectId={projectId} token={props.token} notify={props.notify} />;
      break;
    case "deliverables":
      body = <DeliverablesGallery projectId={projectId} token={props.token} notify={props.notify} />;
      break;
    case "settings":
      body = <SettingsWorkspace />;
      break;
    case "help":
      body = <HelpWorkspace />;
      break;
    default:
      body = <HomeWorkspace token={props.token} onCreateProject={props.onCreateProject} />;
  }

  return <main key={`${ctx.workspace}-${projectId}`} className="ovf-main-scroll" id="workspace-main" tabIndex={-1}>
    {body}
  </main>;
}
