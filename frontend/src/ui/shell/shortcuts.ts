/**
 * Keyboard shortcuts. Kept in one place so the shell handler and the visible
 * reference in Help never disagree.
 */

export function isTypingTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (!element || typeof element.tagName !== "string") return false;
  const tag = element.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || element.isContentEditable === true;
}

export interface ShortcutDefinition {
  keys: string;
  description: string;
}

/**
 * Ctrl+E and Ctrl+N are also native Electron menu accelerators (File menu).
 * The native menu forwards them to the renderer, which runs the same handler,
 * and the renderer keeps focus; there is no duplicate action because both call
 * the identical callback.
 */
export const SHORTCUT_REFERENCE: ShortcutDefinition[] = [
  { keys: "Ctrl+N", description: "Create a project" },
  { keys: "Ctrl+O", description: "Open the project library" },
  { keys: "Ctrl+E", description: "Export - go to Finished Creations" },
  { keys: "Ctrl+K", description: "Command palette" },
  { keys: "Ctrl+1", description: "Home" },
  { keys: "Ctrl+2", description: "Your Workspace" },
  { keys: "Ctrl+3", description: "AI Video Studio" },
  { keys: "Ctrl+4", description: "Narration Studio" },
  { keys: "Ctrl+5", description: "Timeline Editor" },
  { keys: "Ctrl+6", description: "Production Queue" },
  { keys: "Ctrl+7", description: "Review Center" },
  { keys: "Ctrl+8", description: "Finished Creations" },
  { keys: "Ctrl+,", description: "Settings" },
  { keys: "F1", description: "Help and shortcuts" },
  { keys: "Esc", description: "Close a dialog, palette or tool panel" },
];
