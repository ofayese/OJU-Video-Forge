import { type FormEvent, type ReactElement, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { Project } from "../api/types";
import { getDesktopBridge } from "../desktop/bridge";
import { WorkspaceProvider, useWorkspace, type WorkspaceId } from "./workspace-context";
import { WorkspaceShell, useAppShell } from "./components/AppShell";
import { NavRail } from "./components/Navigation";
import { CommandPalette, type PaletteCommand } from "./shell/CommandPalette";
import { isTypingTarget } from "./shell/shortcuts";
import {
  Avatar, Button, IconButton, Modal, ConfirmDialog, ToastHost, Tooltip, useToasts,
  HomeIcon, FolderOpenIcon, ImageIcon, SparklesIcon, MicIcon, FilmIcon, ServerIcon,
  ClipboardCheckIcon, AwardIcon, SettingsIcon, HelpIcon, LayersIcon, SlidersIcon,
} from "./components";
import { LoginScreen } from "./auth/LoginScreen";
import { WorkspaceView, type InspectorContent } from "./shell/WorkspaceView";

const errorText = (error: unknown) => (error instanceof Error ? error.message : "Request failed.");

export interface NavItemDescriptor {
  id: WorkspaceId;
  label: string;
  icon: ReactElement;
  shortcut?: string;
  description: string;
}

export interface NavSectionDescriptor {
  id: string;
  label: string;
  items: NavItemDescriptor[];
}

const NAV_SECTIONS: NavSectionDescriptor[] = [
  {
    id: "create", label: "Create", items: [
      { id: "home", label: "Home", icon: <HomeIcon />, shortcut: "Ctrl+1", description: "Dashboard, recent projects and status" },
      { id: "projects", label: "Your Workspace", icon: <FolderOpenIcon />, shortcut: "Ctrl+2", description: "Project library" },
      { id: "media", label: "Media Library", icon: <ImageIcon />, description: "Uploads and source media" },
      { id: "ai", label: "AI Video Studio", icon: <SparklesIcon />, shortcut: "Ctrl+3", description: "Generate video from a prompt" },
      { id: "narration", label: "Narration Studio", icon: <MicIcon />, shortcut: "Ctrl+4", description: "Narrate an existing recording" },
      { id: "timeline", label: "Timeline Editor", icon: <FilmIcon />, shortcut: "Ctrl+5", description: "Assemble clips and render" },
    ],
  },
  {
    id: "ship", label: "Ship", items: [
      { id: "queue", label: "Production Queue", icon: <ServerIcon />, shortcut: "Ctrl+6", description: "Jobs and renders" },
      { id: "review", label: "Review Center", icon: <ClipboardCheckIcon />, shortcut: "Ctrl+7", description: "Human approval queue" },
      { id: "deliverables", label: "Finished Creations", icon: <AwardIcon />, shortcut: "Ctrl+8", description: "Approved outputs" },
    ],
  },
  {
    id: "system", label: "System", items: [
      { id: "settings", label: "Settings", icon: <SettingsIcon />, shortcut: "Ctrl+,", description: "Connection and preferences" },
      { id: "help", label: "Help & Shortcuts", icon: <HelpIcon />, shortcut: "F1", description: "Keyboard reference and guidance" },
    ],
  },
] as const;

export function activeSectionLabel(workspace: WorkspaceId): string {
  return NAV_SECTIONS.flatMap((section) => section.items).find((item) => item.id === workspace)?.label ?? "Home";
}

export function App() {
  const [session, setSession] = useState<{ token: string; username: string } | null>(null);
  const [error, setError] = useState("");
  const currentToken = useRef("");

  function clear(message = "") {
    currentToken.current = "";
    setSession(null);
    setError(message);
  }

  useEffect(() => {
    api.setUnauthorizedHandler((token) => {
      if (token && token === currentToken.current) clear("Your session expired. Sign in again.");
    });
    const offline = () => clear("Connection lost. Sign in again when the API is available.");
    window.addEventListener("offline", offline);
    return () => {
      api.setUnauthorizedHandler(() => undefined);
      window.removeEventListener("offline", offline);
    };
  }, []);

  async function authenticate(username: string, password: string, register: boolean) {
    if (register) await api.register({ username, password });
    const result = await api.login({ username, password });
    if (!result.access_token) throw new Error("No access token returned.");
    const user = result.user ?? await api.currentUser(result.access_token);
    currentToken.current = result.access_token;
    setSession({ token: result.access_token, username: user.username });
    setError("");
  }

  async function logout() {
    const token = currentToken.current;
    clear();
    try { if (token) await api.logout(token); } catch { /* Local sign-out is unconditional. */ }
  }

  if (!session) return <LoginScreen error={error} onAuthenticate={authenticate} />;
  return <WorkspaceProvider key={session.token}>
    <Workspace token={session.token} username={session.username} onLogout={() => void logout()} />
  </WorkspaceProvider>;
}

function Workspace({ token, username, onLogout }: { token: string; username: string; onLogout: () => void }) {
  const ctx = useWorkspace();
  const { toasts, push, dismiss } = useToasts();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [newProjectRequested, setNewProjectRequested] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [projectError, setProjectError] = useState<unknown>(null);
  const [inspector, setInspector] = useState<InspectorContent | null>(null);
  const bridge = getDesktopBridge();
  const [backend, setBackend] = useState<{ state: string; baseUrl?: string } | null>(null);

  async function loadProjects() {
    setLoadingProjects(true);
    setProjectError(null);
    try {
      const result = await api.listProjects(token);
      ctx.setProjects(result);
      const preferred = result.find((project) => project.id === ctx.selectedProjectId)
        ?? result.find((project) => project.id === ctx.lastProjectId)
        ?? result[0];
      if (preferred && preferred.id !== ctx.selectedProjectId) ctx.selectProject(preferred.id);
    } catch (reason) {
      ctx.setProjects([]);
      setProjectError(reason);
    } finally {
      setLoadingProjects(false);
    }
  }

  useEffect(() => {
    void loadProjects();
  }, [token, refreshKey]);

  useEffect(() => {
    if (!bridge) return;
    let live = true;
    void bridge.getBackendStatus().then((value) => { if (live) setBackend({ state: value.state, baseUrl: value.baseUrl }); });
    const off = bridge.onBackendStatus((value) => setBackend({ state: value.state, baseUrl: value.baseUrl }));
    return () => { live = false; off(); };
  }, [bridge]);

  useEffect(() => {
    if (!bridge) return;
    return bridge.onMenuAction((action) => {
      if (action === "new-project") setNewProjectRequested((value) => value + 1);
      else if (action === "open-project") ctx.navigate("projects");
      else if (action === "export") ctx.navigate("deliverables");
    });
  }, [bridge, ctx]);

  const selectedProject = ctx.projects.find((project) => project.id === ctx.selectedProjectId);
  useEffect(() => {
    if (selectedProject && bridge) void bridge.addRecentProject({ id: selectedProject.id, name: selectedProject.name }).catch(() => undefined);
  }, [selectedProject, bridge]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey;
      if (!mod) {
        if (event.key === "F1") { event.preventDefault(); ctx.navigate("help"); }
        return;
      }
      if (isTypingTarget(event.target) && event.key.toLowerCase() !== "k") return;
      const key = event.key.toLowerCase();
      const map: Record<string, () => void> = {
        n: () => setNewProjectRequested((value) => value + 1),
        o: () => ctx.navigate("projects"),
        e: () => ctx.navigate("deliverables"),
        k: () => setPaletteOpen(true),
        "1": () => ctx.navigate("home"),
        "2": () => ctx.navigate("projects"),
        "3": () => ctx.navigate("ai"),
        "4": () => ctx.navigate("narration"),
        "5": () => ctx.navigate("timeline"),
        "6": () => ctx.navigate("queue"),
        "7": () => ctx.navigate("review"),
        "8": () => ctx.navigate("deliverables"),
        ",": () => ctx.navigate("settings"),
      };
      const run = map[key];
      if (!run) return;
      event.preventDefault();
      run();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [ctx]);

  const commands = useMemo<PaletteCommand[]>(() => {
    const nav: PaletteCommand[] = NAV_SECTIONS.flatMap((section) => section.items.map((item) => ({
      id: `nav-${item.id}`, label: item.label, group: "Go to", shortcut: item.shortcut,
      icon: item.icon, keywords: item.description, run: () => ctx.navigate(item.id as WorkspaceId),
    })));
    const projectCommands: PaletteCommand[] = ctx.projects.map((project) => ({
      id: `project-${project.id}`, label: project.name, group: "Open project",
      run: () => {
        const same = project.id === ctx.selectedProjectId;
        ctx.selectProject(project.id);
        ctx.navigate(same ? "timeline" : "projects");
        if (!same) push({ title: "Project opened", message: project.name, variant: "success" });
      },
    }));
    return [
      { id: "new-project", label: "Create a project", group: "Actions", shortcut: "Ctrl+N", run: () => setNewProjectRequested((value) => value + 1) },
      { id: "sync-projects", label: "Sync projects", group: "Actions", run: () => setRefreshKey((value) => value + 1) },
      ...nav,
      ...projectCommands,
    ];
  }, [ctx, push]);

  function createProject(name: string) {
    void (async () => {
      try {
        const project = await api.createProject({ name }, token);
        ctx.setProjects([project, ...ctx.projects]);
        ctx.selectProject(project.id);
        push({ title: "Project created", message: project.name, variant: "success" });
      } catch (reason) {
        push({ title: "Couldn't create the project", message: errorText(reason), variant: "danger" });
      }
    })();
  }

  return <WorkspaceShell inspector={inspector?.node} inspectorLabel={inspector?.title}>
    <ShellChrome
      username={username}
      onLogout={onLogout}
      backend={backend}
      selectedProject={selectedProject}
      onOpenPalette={() => setPaletteOpen(true)}
      onNewProject={() => setNewProjectRequested((value) => value + 1)}
    >
      <WorkspaceView
        token={token}
        loadingProjects={loadingProjects}
        projectError={projectError}
        onCreateProject={() => setNewProjectRequested((value) => value + 1)}
        onRefreshProjects={() => setRefreshKey((value) => value + 1)}
        onInspector={setInspector}
        notify={push}
      />
    </ShellChrome>
    <CreateProjectModal
      requestedCount={newProjectRequested}
      onClose={() => setNewProjectRequested(0)}
      onCreate={createProject}
    />
    {paletteOpen && <CommandPalette commands={commands} onClose={() => setPaletteOpen(false)} />}
    <ConfirmDialog
      isOpen={ctx.leavePending}
      onClose={ctx.cancelLeave}
      onConfirm={ctx.confirmLeave}
      title="Discard unsaved edits?"
      message={ctx.unsavedReason ?? "There are unsaved edits."}
      confirmLabel="Discard and continue"
      cancelLabel="Keep editing"
      variant="danger"
    />
    <ToastHost toasts={toasts} onDismiss={dismiss} />
  </WorkspaceShell>;
}

function ShellChrome({ username, onLogout, backend, selectedProject, onOpenPalette, onNewProject, children }: {
  username: string;
  onLogout: () => void;
  backend: { state: string; baseUrl?: string } | null;
  selectedProject?: Project;
  onOpenPalette: () => void;
  onNewProject: () => void;
  children: React.ReactNode;
}) {
  const ctx = useWorkspace();
  const { isNavCollapsed, toggleNavCollapse, isInspectorOpen, toggleInspector } = useAppShell();
  const activeLabel = activeSectionLabel(ctx.workspace);

  return <div className="ovf-app">
    <NavRail
      sections={NAV_SECTIONS.map((section) => ({ id: section.id, label: section.label, items: section.items.map((item) => ({ ...item })) }))}
      selectedId={ctx.workspace}
      onSelect={(id) => ctx.navigate(id as WorkspaceId)}
      collapsed={isNavCollapsed}
      onToggleCollapse={toggleNavCollapse}
      brand={<span className="ovf-brand">
        <span className="ovf-brand-mark" aria-hidden="true"><LayersIcon size={18} /></span>
        <span className="ovf-brand-text"><strong>OJU Video Forge</strong><span>Production Suite</span></span>
      </span>}
      brandCollapsed={<span className="ovf-brand-mark" aria-hidden="true"><LayersIcon size={18} /></span>}
      footer={<div className="ovf-row-nowrap">
        <Avatar name={username} size="sm" />
        {!isNavCollapsed && <div style={{ flex: 1, minWidth: 0 }} className="ovf-truncate">
          <div className="ovf-truncate" style={{ fontSize: "var(--font-size-xs)", fontWeight: 600 }}>{username}</div>
          <div className="ovf-meta">Local operator</div>
        </div>}
        <Tooltip content="Sign out"><IconButton label="Sign out" onClick={onLogout} icon={<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" y1="12" x2="9" y2="12" /></svg>} /></Tooltip>
      </div>}
    />
    <div className="ovf-shell-main">
      <header className="ovf-topbar">
        <div className="ovf-crumbs">
          <h1>{activeLabel}</h1>
          {selectedProject && ["media", "ai", "narration", "timeline", "queue", "review", "deliverables"].includes(ctx.workspace) && <>
            <span className="ovf-crumb-sep" aria-hidden="true">/</span>
            <button type="button" className="ovf-project-switcher" onClick={() => ctx.navigate("projects")} title="Change project">
              <span className="dot" aria-hidden="true" />
              <span>{selectedProject.name}</span>
            </button>
          </>}
        </div>
        <div className="ovf-topbar-actions">
          {backend && <span className={`ovf-status-chip ${backend.state === "online" ? "online" : "offline"}`} title={backend.baseUrl ?? undefined}>
            <span className="dot" aria-hidden="true" />{backend.state === "online" ? "Backend connected" : backend.state === "offline" ? "Backend offline" : "Checking backend"}
          </span>}
          <button type="button" className="ovf-button ovf-button-secondary ovf-button-sm" onClick={onOpenPalette} title="Command palette (Ctrl+K)">
            Search <kbd className="ovf-kbd">Ctrl+K</kbd>
          </button>
          <button type="button" className="ovf-button ovf-button-primary ovf-button-sm" onClick={onNewProject} title="Create a project (Ctrl+N)">New Project</button>
          <Tooltip content={isInspectorOpen ? "Hide inspector" : "Show inspector"}>
            <IconButton label={isInspectorOpen ? "Hide inspector" : "Show inspector"} onClick={toggleInspector} icon={<SlidersIcon size={16} />} />
          </Tooltip>
        </div>
      </header>
      {children}
    </div>
  </div>;
}

function CreateProjectModal({ requestedCount, onClose, onCreate }: { requestedCount: number; onClose: () => void; onCreate: (name: string) => void }) {
  const [name, setName] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => { if (requestedCount > 0) { setName(""); setOpen(true); } }, [requestedCount]);
  function close() { setOpen(false); onClose(); }
  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    setOpen(false);
    onCreate(trimmed);
    onClose();
  }
  return <Modal isOpen={open} onClose={close} title="Create a project" description="Projects group media, narrations, renders and human reviews." size="sm"
    footer={<><Button variant="ghost" onClick={close}>Cancel</Button><Button type="submit" form="create-project-form" disabled={!name.trim()}>Create Project</Button></>}>
    <form id="create-project-form" onSubmit={submit} className="ovf-stack-sm">
      <label className="ovf-label" htmlFor="new-project-name">Project name</label>
      <input id="new-project-name" className="ovf-input" autoFocus maxLength={128} required value={name}
        placeholder="e.g. Hydraulic press safety induction" onChange={(event) => setName(event.target.value)} />
      <p className="ovf-meta">Project creation is recorded against your account. Nothing else is required to begin.</p>
    </form>
  </Modal>;
}
