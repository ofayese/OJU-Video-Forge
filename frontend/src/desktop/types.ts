/**
 * Types for the Electron preload bridge exposed on `window.ovf`.
 * Present only inside the OJU Video Forge desktop shell; undefined in a browser.
 */

export interface DesktopAppInfo {
  name: string;
  version: string;
  isPackaged: boolean;
  platform: string;
}

export interface DesktopVersionInfo {
  appVersion: string;
  electron: string;
  chrome: string;
  node: string;
  v8: string;
  platform: string;
  arch: string;
}

export interface DesktopBackendReport {
  reachable: boolean;
  live: boolean;
  ready: boolean;
  https: boolean;
  identity: { title?: string; version?: string } | null;
  dependencies: unknown;
  error?: string;
  auth?: { available: boolean; reason: string };
  version?: { status: "compatible" | "warning" | "incompatible"; message: string };
}

export interface DesktopBackendStatus {
  state: "online" | "offline" | "unknown";
  report: DesktopBackendReport | null;
  baseUrl?: string;
  checkedAt: string | null;
}

export interface DesktopConfig {
  mode: "remote" | "local";
  remoteBaseUrl: string;
  localBaseUrl: string;
  localStartCommand: string;
  localStopOnQuit: boolean;
  expectedApiMajor: number;
  allowInsecureHttp: boolean;
  startMinimized: boolean;
}

export interface DesktopRecentProject {
  id: string;
  name: string;
  backend: string;
  openedAt: string;
}

export interface DesktopDialogResult {
  canceled: boolean;
  filePath?: string;
}

export interface DesktopPickedFile {
  ok: boolean;
  reason?: string;
  name?: string;
  size?: number;
  data?: ArrayBuffer;
}

export type DesktopMenuAction =
  | "open-settings"
  | "open-about"
  | "new-project"
  | "open-project"
  | "export";

export interface DesktopBridge {
  isDesktop: true;
  getAppInfo(): Promise<DesktopAppInfo>;
  getVersionInfo(): Promise<DesktopVersionInfo>;
  getBackendStatus(): Promise<DesktopBackendStatus>;
  testBackend(url?: string): Promise<{ ok: boolean; reason?: string; report?: DesktopBackendReport; url?: string }>;
  onBackendStatus(cb: (status: DesktopBackendStatus) => void): () => void;
  getConfig(): Promise<DesktopConfig>;
  setConfig(patch: Partial<DesktopConfig>): Promise<DesktopConfig>;
  onPreferenceChanged(cb: (config: DesktopConfig) => void): () => void;
  getRecentProjects(): Promise<DesktopRecentProject[]>;
  addRecentProject(project: { id: string; name: string }): Promise<DesktopRecentProject[]>;
  openFile(options?: { title?: string; filters?: { name: string; extensions: string[] }[] }): Promise<DesktopDialogResult>;
  saveFile(options?: { title?: string; defaultPath?: string; filters?: { name: string; extensions: string[] }[] }): Promise<DesktopDialogResult>;
  readPickedFile(filePath: string): Promise<DesktopPickedFile>;
  openExternal(url: string): Promise<{ ok: boolean; reason?: string }>;
  notify(payload: { title: string; body: string }): Promise<{ ok: boolean }>;
  onMenuAction(cb: (action: DesktopMenuAction) => void): () => void;
}

declare global {
  interface Window {
    ovf?: DesktopBridge;
  }
}

export { };
