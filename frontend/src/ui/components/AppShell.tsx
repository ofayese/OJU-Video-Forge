import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

interface AppShellState {
  /** Rail preference is persisted per browser profile, not per session. */
  isNavCollapsed: boolean;
  toggleNavCollapse: () => void;
  isInspectorOpen: boolean;
  toggleInspector: () => void;
  setInspectorOpen: (open: boolean) => void;
  /** Inspector is forced into a drawer when the window is too narrow for three regions. */
  inspectorAsDrawer: boolean;
}

const AppShellContext = createContext<AppShellState | null>(null);

export function useAppShell(): AppShellState {
  const context = useContext(AppShellContext);
  if (!context) throw new Error("useAppShell must be used within an AppShellProvider");
  return context;
}

const NAV_PREFERENCE_KEY = "oju.shell.navCollapsed";
const INSPECTOR_PREFERENCE_KEY = "oju.shell.inspectorOpen";

function readPreference(key: string, fallback: boolean): boolean {
  try {
    const value = globalThis.localStorage?.getItem(key);
    return value === null || value === undefined ? fallback : value === "true";
  } catch {
    return fallback;
  }
}

function writePreference(key: string, value: boolean) {
  try { globalThis.localStorage?.setItem(key, String(value)); } catch { /* storage may be unavailable */ }
}

/** True when the three-region layout no longer fits: the inspector becomes a drawer. */
function useNarrowViewport(threshold = 1280): boolean {
  const [narrow, setNarrow] = useState(() =>
    typeof globalThis.matchMedia === "function" ? globalThis.matchMedia(`(max-width: ${threshold}px)`).matches : false);
  useEffect(() => {
    if (typeof globalThis.matchMedia !== "function") return;
    const query = globalThis.matchMedia(`(max-width: ${threshold}px)`);
    const update = () => setNarrow(query.matches);
    update();
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, [threshold]);
  return narrow;
}

export interface WorkspaceShellProps {
  children: ReactNode;
  /** Optional right-hand inspector. Omit for read-only galleries. */
  inspector?: ReactNode;
  inspectorLabel?: string;
  /** Override the automatic narrow-window drawer behavior. */
  forceDrawer?: boolean;
}

/**
 * The application frame: sidebar, main region and an optional collapsible,
 * resizable inspector region. The rail and inspector preferences survive a
 * reload; the inspector collapses to a drawer below 1280px so it never covers
 * the main workspace at small window sizes.
 */
export function WorkspaceShell({ children, inspector, inspectorLabel = "Inspector", forceDrawer }: WorkspaceShellProps) {
  const [isNavCollapsed, setIsNavCollapsed] = useState(() => readPreference(NAV_PREFERENCE_KEY, false));
  const [isInspectorOpen, setIsInspectorOpen] = useState(() => readPreference(INSPECTOR_PREFERENCE_KEY, false));
  const [inspectorWidth, setInspectorWidth] = useState(320);
  const narrow = useNarrowViewport();
  const inspectorAsDrawer = Boolean(inspector) && (forceDrawer ?? narrow);
  const resizing = useRef(false);

  const toggleNavCollapse = useCallback(() => {
    setIsNavCollapsed((value) => { writePreference(NAV_PREFERENCE_KEY, !value); return !value; });
  }, []);
  const setInspectorOpen = useCallback((open: boolean) => {
    setIsInspectorOpen(open);
    writePreference(INSPECTOR_PREFERENCE_KEY, open);
  }, []);
  const toggleInspector = useCallback(() => setInspectorOpen(!isInspectorOpen), [isInspectorOpen, setInspectorOpen]);

  useEffect(() => {
    const onMove = (event: MouseEvent) => {
      if (!resizing.current) return;
      const next = Math.min(520, Math.max(280, window.innerWidth - event.clientX));
      setInspectorWidth(next);
    };
    const onUp = () => {
      resizing.current = false;
      document.body.classList.remove("ovf-resizing");
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => { window.removeEventListener("mousemove", onMove); window.removeEventListener("mouseup", onUp); };
  }, []);

  const showInspector = Boolean(inspector) && isInspectorOpen;
  return (
    <AppShellContext.Provider value={{ isNavCollapsed, toggleNavCollapse, isInspectorOpen, toggleInspector, setInspectorOpen, inspectorAsDrawer }}>
      <div className={`ovf-shell${isNavCollapsed ? " rail-collapsed" : ""}${showInspector ? " inspector-open" : ""}`}>
        <div className="ovf-shell-main">{children}</div>
        {showInspector && (
          <>
            {inspectorAsDrawer && <div className="ovf-drawer-scrim" onClick={() => setInspectorOpen(false)} aria-hidden="true" />}
            <aside
              className={`ovf-inspector${inspectorAsDrawer ? " is-drawer" : ""}`}
              aria-label={inspectorLabel}
              style={inspectorAsDrawer ? undefined : { width: inspectorWidth }}
            >
              {!inspectorAsDrawer && (
                <div
                  className="ovf-inspector-resize"
                  role="separator"
                  aria-orientation="vertical"
                  aria-label="Resize inspector"
                  onMouseDown={() => { resizing.current = true; document.body.classList.add("ovf-resizing"); }}
                />
              )}
              <header className="ovf-inspector-head">
                <h2>{inspectorLabel}</h2>
                <button type="button" className="ovf-icon-button ovf-icon-button-sm" aria-label="Close inspector" onClick={() => setInspectorOpen(false)}>✕</button>
              </header>
              <div className="ovf-inspector-body">{inspector}</div>
            </aside>
          </>
        )}
      </div>
    </AppShellContext.Provider>
  );
}

export function AppShell({ children, inspector }: { children: ReactNode; inspector?: ReactNode }) {
  return <WorkspaceShell inspector={inspector}>{children}</WorkspaceShell>;
}
