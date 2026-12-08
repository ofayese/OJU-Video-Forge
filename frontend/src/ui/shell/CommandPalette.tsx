import { useCallback, useEffect, useState, type ReactNode } from "react";
import { CommandIcon, HomeIcon, FolderOpenIcon, SearchIcon, ArrowRightIcon, PlusIcon, SettingsIcon } from "../components";

export interface PaletteCommand {
  id: string;
  label: string;
  group: string;
  shortcut?: string;
  icon?: ReactNode;
  keywords?: string;
  run: () => void;
}

export interface CommandPaletteProps {
  commands: PaletteCommand[];
  onClose: () => void;
}

/** Ctrl+K quick switcher. Filters on label, group and keywords; arrows + Enter run. */
export function CommandPalette({ commands, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const filtered = commands.filter((command) => {
    const haystack = `${command.label} ${command.group} ${command.keywords ?? ""}`.toLowerCase();
    return !query.trim() || haystack.includes(query.trim().toLowerCase());
  });

  useEffect(() => { setActive(0); }, [query]);

  const run = useCallback((command: PaletteCommand | undefined) => {
    if (!command) return;
    onClose();
    command.run();
  }, [onClose]);

  return (
    <div className="ovf-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="ovf-dialog ovf-dialog-md" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="ovf-dialog-head">
          <div style={{ display: "flex", alignItems: "center", gap: "var(--space-3)", flex: 1 }}>
            <SearchIcon size={18} />
            <input
              autoFocus
              className="ovf-input"
              style={{ border: "none", background: "transparent", fontSize: "var(--font-size-md)" }}
              placeholder="Search commands, projects and panels…"
              value={query}
              aria-label="Search commands"
              aria-controls="ovf-palette-list"
              aria-activedescendant={filtered[active] ? `palette-${filtered[active].id}` : undefined}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") { event.preventDefault(); setActive((value) => Math.min(filtered.length - 1, value + 1)); }
                if (event.key === "ArrowUp") { event.preventDefault(); setActive((value) => Math.max(0, value - 1)); }
                if (event.key === "Enter") { event.preventDefault(); run(filtered[active]); }
                if (event.key === "Escape") { event.preventDefault(); onClose(); }
              }}
            />
          </div>
          <button type="button" className="ovf-icon-button" aria-label="Close command palette" onClick={onClose}>✕</button>
        </div>
        <div className="ovf-dialog-body">
          <div id="ovf-palette-list" className="ovf-palette-list" role="listbox" aria-label="Commands">
            {filtered.length === 0 && <p className="ovf-muted">No commands match “{query}”.</p>}
            {filtered.map((command, index) => (
              <button
                key={command.id}
                id={`palette-${command.id}`}
                type="button"
                role="option"
                aria-selected={index === active}
                className={`ovf-palette-item${index === active ? " is-active" : ""}`}
                onMouseEnter={() => setActive(index)}
                onClick={() => run(command)}
              >
                <span aria-hidden="true" style={{ display: "grid", placeItems: "center", width: 18 }}>{command.icon ?? <ArrowRightIcon size={16} />}</span>
                <span className="ovf-palette-label">{command.label}</span>
                <span className="ovf-meta">{command.group}</span>
                {command.shortcut && <kbd className="ovf-kbd">{command.shortcut}</kbd>}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export const paletteIcons = { home: <HomeIcon size={16} />, open: <FolderOpenIcon size={16} />, create: <PlusIcon size={16} />, settings: <SettingsIcon size={16} />, command: <CommandIcon size={16} /> };
