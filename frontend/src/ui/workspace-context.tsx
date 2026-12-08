import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import type { Project, TimelineClip, TimelineOverlay } from "../api/types";

export type WorkspaceId =
  | "home"
  | "projects"
  | "media"
  | "ai"
  | "narration"
  | "timeline"
  | "queue"
  | "review"
  | "deliverables"
  | "settings"
  | "help";

export interface TimelineDraft {
  clips: TimelineClip[];
  title: TimelineOverlay | undefined;
  captions: TimelineOverlay[];
  audioId: string;
  audioIn: number;
  volume: number;
  /** Set by the timeline when it holds edits not yet submitted as a render. */
  dirty: boolean;
}

export function emptyTimelineDraft(): TimelineDraft {
  return { clips: [], title: undefined, captions: [], audioId: "", audioIn: 0, volume: 100, dirty: false };
}

interface WorkspaceState {
  workspace: WorkspaceId;
  navigate: (workspace: WorkspaceId) => void;
  projects: Project[];
  setProjects: (projects: Project[]) => void;
  selectedProjectId: string;
  selectProject: (id: string) => void;
  /** Last project the user actually opened, used by "Continue editing". */
  lastProjectId: string;
  timelineDraft: TimelineDraft;
  setTimelineDraft: (draft: TimelineDraft) => void;
  /** A guard registered by the active workspace; returns true when leaving is safe. */
  registerLeaveGuard: (guard: (() => boolean) | null) => void;
  confirmLeave: () => boolean;
}

const WorkspaceContext = createContext<WorkspaceState | null>(null);

export function useWorkspace(): WorkspaceState {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("useWorkspace must be used within a WorkspaceProvider");
  return context;
}

/**
 * Shared navigation + project context for the shell. It intentionally holds no
 * credentials; the bearer session remains in App's state. The timeline draft
 * lives here so switching workspaces does not discard unsaved clip edits.
 */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [workspace, setWorkspace] = useState<WorkspaceId>("home");
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [lastProjectId, setLastProjectId] = useState("");
  const [timelineDraft, setTimelineDraftState] = useState<TimelineDraft>(emptyTimelineDraft);
  const guard = useRef<(() => boolean) | null>(null);
  // Drafts are keyed by project; a project switch discards another project's
  // draft only after the leave guard has agreed.
  const draftProject = useRef("");

  const registerLeaveGuard = useCallback((next: (() => boolean) | null) => { guard.current = next; }, []);
  const confirmLeave = useCallback(() => (guard.current ? guard.current() : true), []);

  const navigate = useCallback((next: WorkspaceId) => {
    if (!confirmLeave()) return;
    setWorkspace(next);
  }, [confirmLeave]);

  const selectProject = useCallback((id: string) => {
    if (id === selectedProjectId) return;
    if (!confirmLeave()) return;
    setSelectedProjectId(id);
    setLastProjectId(id);
    setTimelineDraftState(emptyTimelineDraft());
    draftProject.current = id;
  }, [confirmLeave, selectedProjectId]);

  const setTimelineDraft = useCallback((draft: TimelineDraft) => {
    draftProject.current = selectedProjectId;
    setTimelineDraftState(draft);
  }, [selectedProjectId]);

  const value = useMemo<WorkspaceState>(() => ({
    workspace,
    navigate,
    projects,
    setProjects,
    selectedProjectId,
    selectProject,
    lastProjectId,
    timelineDraft,
    setTimelineDraft,
    registerLeaveGuard,
    confirmLeave,
  }), [workspace, navigate, projects, selectedProjectId, selectProject, lastProjectId, timelineDraft, setTimelineDraft, registerLeaveGuard, confirmLeave]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
