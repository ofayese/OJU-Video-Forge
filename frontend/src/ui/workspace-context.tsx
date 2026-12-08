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
  /** Why the current draft is unsafe to abandon, or null when nothing is dirty. */
  unsavedReason: string | null;
  /** True when a blocked navigation is waiting for the user's confirmation. */
  leavePending: boolean;
  /** Accept the pending navigation and discard the unsaved edits. */
  confirmLeave: () => void;
  cancelLeave: () => void;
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
  // When a guard blocks the move we keep the destination and offer the user an
  // in-app confirmation instead of a blocking window.confirm().
  const [pendingLeave, setPendingLeave] = useState<null | { run: () => void }>(null);
  // Drafts are keyed by project; a project switch discards another project's
  // draft only after the leave guard has agreed.
  const draftProject = useRef("");
  // The provider also reads the live draft directly, so the guard cannot depend
  // on an effect having run first (React batches the edit and the navigation).
  const draftRef = useRef<TimelineDraft>(timelineDraft);
  draftRef.current = timelineDraft;

  const registerLeaveGuard = useCallback((next: (() => boolean) | null) => { guard.current = next; }, []);
  const isUnsafeToLeave = useCallback((): boolean => {
    if (guard.current && !guard.current()) return true;
    return draftRef.current.dirty;
  }, []);

  /** Runs a navigation. If the guard vetoes it, the move is offered for confirmation. */
  const guarded = useCallback((run: () => void) => {
    if (isUnsafeToLeave()) {
      setPendingLeave({ run });
      return;
    }
    run();
  }, [isUnsafeToLeave]);
  const confirmLeave = useCallback(() => {
    const pending = pendingLeave;
    setPendingLeave(null);
    if (pending) {
      guard.current = null; // the user accepted the loss of this draft
      draftRef.current = { ...draftRef.current, dirty: false };
      setTimelineDraftState(emptyTimelineDraft());
      pending.run();
    }
  }, [pendingLeave]);
  const cancelLeave = useCallback(() => setPendingLeave(null), []);

  const navigate = useCallback((next: WorkspaceId) => {
    guarded(() => { setWorkspace(next); });
  }, [guarded]);

  const selectProject = useCallback((id: string) => {
    if (id === selectedProjectId) return;
    guarded(() => {
      setSelectedProjectId(id);
      setLastProjectId(id);
      setTimelineDraftState(emptyTimelineDraft());
      draftProject.current = id;
    });
  }, [guarded, selectedProjectId]);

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
    unsavedReason: timelineDraft.dirty ? "The timeline has edits that have not been submitted as a render." : null,
    leavePending: pendingLeave !== null,
    confirmLeave,
    cancelLeave,
  }), [workspace, navigate, projects, selectedProjectId, selectProject, lastProjectId, timelineDraft, setTimelineDraft, registerLeaveGuard, confirmLeave, cancelLeave, pendingLeave]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
