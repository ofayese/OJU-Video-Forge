import { type ReactNode, useState, useRef, useEffect } from "react";

export interface NavItem {
  id: string;
  label: string;
  icon: ReactNode;
  badge?: string | number;
  disabled?: boolean;
  shortcut?: string;
  /** Optional short description shown as the tooltip in collapsed mode. */
  description?: string;
}

export interface NavSection {
  id: string;
  label?: string;
  items: NavItem[];
}

export interface NavRailProps {
  sections: NavSection[];
  selectedId: string;
  onSelect: (id: string) => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  brand?: ReactNode;
  brandCollapsed?: ReactNode;
  footer?: ReactNode;
  className?: string;
}

/**
 * Persistent left navigation. In expanded mode it shows grouped labels and
 * shortcut hints; collapsed it becomes an icon rail with accessible names and
 * tooltips. The active item carries `aria-current="page"`.
 */
export function NavRail({
  sections, selectedId, onSelect, collapsed = false, onToggleCollapse,
  brand, brandCollapsed, footer, className = "",
}: NavRailProps) {
  return (
    <nav className={`ovf-rail${collapsed ? " is-collapsed" : ""}${className ? ` ${className}` : ""}`} aria-label="Main navigation">
      <div className="ovf-rail-brand">
        {collapsed ? brandCollapsed : brand}
      </div>
      {onToggleCollapse && (
        <button
          type="button"
          className="ovf-rail-toggle"
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand navigation" : "Collapse navigation"}
        >
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {collapsed ? <polyline points="9 18 15 12 9 6" /> : <polyline points="15 18 9 12 15 6" />}
          </svg>
        </button>
      )}
      <div className="ovf-rail-scroll">
        {sections.map((section) => (
          <div className="ovf-rail-section" key={section.id}>
            {!collapsed && section.label && <p className="ovf-rail-section-label">{section.label}</p>}
            {section.items.map((item) => {
              const active = selectedId === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`ovf-rail-item${active ? " is-active" : ""}`}
                  onClick={() => !item.disabled && onSelect(item.id)}
                  disabled={item.disabled}
                  aria-current={active ? "page" : undefined}
                  aria-label={item.label}
                  title={collapsed ? `${item.label}${item.shortcut ? ` (${item.shortcut})` : ""}` : item.description}
                >
                  <span className="ovf-rail-icon" aria-hidden="true">{item.icon}</span>
                  {!collapsed && (
                    <>
                      <span className="ovf-rail-label">{item.label}</span>
                      {item.badge !== undefined && item.badge !== "" && <span className="ovf-rail-badge">{item.badge}</span>}
                      {item.shortcut && <kbd className="ovf-kbd">{item.shortcut}</kbd>}
                    </>
                  )}
                  {collapsed && item.badge !== undefined && item.badge !== "" && item.badge !== 0 && <span className="ovf-rail-dot" aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        ))}
      </div>
      {footer && <div className="ovf-rail-footer">{footer}</div>}
    </nav>
  );
}

export interface TabItem {
  id: string;
  label: string;
  icon?: ReactNode;
  disabled?: boolean;
  badge?: string | number;
  /** Optional hint rendered in the tab's tooltip, e.g. why it is disabled. */
  hint?: string;
}

export interface TabsProps {
  items: TabItem[];
  selectedId: string;
  onSelect: (id: string) => void;
  variant?: "underline" | "pills";
  label?: string;
  fullWidth?: boolean;
}

/** WAI-ARIA tabs with arrow-key navigation between enabled tabs. */
export function Tabs({ items, selectedId, onSelect, variant = "underline", label = "View", fullWidth = false }: TabsProps) {
  const listRef = useRef<HTMLDivElement>(null);
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    const enabled = items.filter((item) => !item.disabled);
    if (!enabled.length) return;
    event.preventDefault();
    const index = enabled.findIndex((item) => item.id === selectedId);
    const next = event.key === "Home" ? enabled[0]
      : event.key === "End" ? enabled[enabled.length - 1]
        : event.key === "ArrowRight" ? enabled[(index + 1 + enabled.length) % enabled.length]
          : enabled[(index - 1 + enabled.length) % enabled.length];
    onSelect(next.id);
    const button = listRef.current?.querySelector<HTMLElement>(`#${CSS.escape(`${next.id}-tab`)}`);
    button?.focus();
  };

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label={label}
      className={`ovf-tabs ovf-tabs-${variant}${fullWidth ? " is-full" : ""}`}
      onKeyDown={onKeyDown}
    >
      {items.map((item) => {
        const selected = item.id === selectedId;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`${item.id}-tab`}
            aria-selected={selected}
            aria-controls={`${item.id}-panel`}
            tabIndex={selected ? 0 : -1}
            disabled={item.disabled}
            title={item.hint}
            className={`ovf-tab${selected ? " is-active" : ""}`}
            onClick={() => !item.disabled && onSelect(item.id)}
          >
            {item.icon && <span className="ovf-tab-icon" aria-hidden="true">{item.icon}</span>}
            <span>{item.label}</span>
            {item.badge !== undefined && <span className="ovf-tab-badge">{item.badge}</span>}
          </button>
        );
      })}
    </div>
  );
}

export interface TabPanelProps {
  id: string;
  selectedId: string;
  children: ReactNode;
  "aria-labelledby"?: string;
}

export function TabPanel({ id, selectedId, children, "aria-labelledby": labelledby }: TabPanelProps) {
  const isSelected = selectedId === id;
  return (
    <div
      role="tabpanel"
      id={`${id}-panel`}
      aria-labelledby={labelledby || `${id}-tab`}
      tabIndex={0}
      hidden={!isSelected}
      className="ovf-tabpanel"
    >
      {isSelected && children}
    </div>
  );
}

export interface AccordionItem {
  id: string;
  title: string;
  subtitle?: string;
  content: ReactNode;
  icon?: ReactNode;
  disabled?: boolean;
  defaultOpen?: boolean;
}

export interface AccordionProps {
  items: AccordionItem[];
  allowMultiple?: boolean;
}

/** Accessible disclosure list for advanced settings. */
export function Accordion({ items, allowMultiple = false }: AccordionProps) {
  const [openIds, setOpenIds] = useState<Set<string>>(() => new Set(items.filter((item) => item.defaultOpen).map((item) => item.id)));
  const toggle = (id: string) => {
    setOpenIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else {
        if (!allowMultiple) next.clear();
        next.add(id);
      }
      return next;
    });
  };
  return (
    <div className="ovf-accordion">
      {items.map((item) => {
        const open = openIds.has(item.id);
        return (
          <div className="ovf-accordion-item" key={item.id}>
            <h3 className="ovf-accordion-heading">
              <button
                type="button"
                className="ovf-accordion-trigger"
                aria-expanded={open}
                aria-controls={`${item.id}-content`}
                id={`${item.id}-header`}
                disabled={item.disabled}
                onClick={() => toggle(item.id)}
              >
                {item.icon && <span className="ovf-accordion-icon" aria-hidden="true">{item.icon}</span>}
                <span className="ovf-accordion-titles">
                  <span className="ovf-accordion-title">{item.title}</span>
                  {item.subtitle && <span className="ovf-accordion-subtitle">{item.subtitle}</span>}
                </span>
                <span className="ovf-accordion-chevron" aria-hidden="true" data-open={open}>▾</span>
              </button>
            </h3>
            <div
              id={`${item.id}-content`}
              role="region"
              aria-labelledby={`${item.id}-header`}
              hidden={!open}
              className="ovf-accordion-body"
            >
              {item.content}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Fires `onOpenChange` when the pointer enters/leaves a disclosure. Kept small for menus. */
export function useDismiss(onDismiss: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const handler = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) onDismiss();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [onDismiss]);
  return ref;
}
