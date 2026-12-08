import { type ReactNode, type HTMLAttributes, type MouseEvent, useState } from "react";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  variant?: "default" | "elevated" | "outlined";
  padding?: "none" | "sm" | "md" | "lg";
  /** Adds hover affordance. Use only when the card itself performs an action. */
  interactive?: boolean;
}

export function Card({ variant = "default", padding = "md", interactive = false, children, className = "", onClick, ...props }: CardProps) {
  const handleKey = onClick
    ? (event: React.KeyboardEvent<HTMLDivElement>) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        onClick(event as unknown as MouseEvent<HTMLDivElement>);
      }
    }
    : undefined;
  return (
    <div
      className={`ovf-card ovf-card-${variant} ovf-card-pad-${padding}${interactive ? " is-interactive" : ""}${className ? ` ${className}` : ""}`}
      onClick={onClick}
      onKeyDown={handleKey}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      {...props}
    >
      {children}
    </div>
  );
}

export interface PanelProps extends HTMLAttributes<HTMLElement> {
  title?: string;
  subtitle?: string;
  action?: ReactNode;
  collapsible?: boolean;
  defaultOpen?: boolean;
  padding?: "none" | "sm" | "md" | "lg";
  icon?: ReactNode;
}

/**
 * A titled surface. Collapsible panels are real disclosure widgets: the header
 * is a button with `aria-expanded`, and the body stays mounted when closed so
 * an unsaved form does not lose its DOM state.
 */
export function Panel({
  title, subtitle, action, collapsible = false, defaultOpen = true, padding = "md",
  children, className = "", icon, ...props
}: PanelProps) {
  const [open, setOpen] = useState(defaultOpen);
  const headingId = `panel-${(title ?? "section").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  const bodyId = `${headingId}-body`;
  const hasHeader = Boolean(title || action || collapsible);
  return (
    <section className={`ovf-panel${className ? ` ${className}` : ""}`} aria-labelledby={title ? headingId : undefined} {...props}>
      {hasHeader && (
        <header className="ovf-panel-head">
          {collapsible && (
            <button
              type="button"
              className="ovf-panel-disclosure"
              aria-expanded={open}
              aria-controls={bodyId}
              onClick={() => setOpen((value) => !value)}
            >
              <span className="ovf-panel-chevron" aria-hidden="true" data-open={open}>▾</span>
              <span className="ovf-panel-titles">
                {title && <h2 id={headingId}>{title}</h2>}
                {subtitle && <p>{subtitle}</p>}
              </span>
            </button>
          )}
          {!collapsible && (
            <div className="ovf-panel-titles">
              {icon && <span className="ovf-panel-icon" aria-hidden="true">{icon}</span>}
              {title && <h2 id={headingId}>{title}</h2>}
              {subtitle && <p>{subtitle}</p>}
            </div>
          )}
          {action && <div className="ovf-panel-action">{action}</div>}
        </header>
      )}
      <div id={bodyId} className={`ovf-panel-body ovf-panel-pad-${padding}`} hidden={collapsible && !open}>
        {children}
      </div>
    </section>
  );
}

export type BadgeTone = "default" | "success" | "warning" | "danger" | "info" | "neutral";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeTone;
  size?: "sm" | "md";
  dot?: boolean;
}

export function Badge({ variant = "default", size = "md", dot = false, children, className = "", ...props }: BadgeProps) {
  return (
    <span className={`ovf-badge ovf-badge-${variant} ovf-badge-${size}${className ? ` ${className}` : ""}`} {...props}>
      {dot && <span className="ovf-badge-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}

/** Maps an API job/narration status to a truthful badge tone and label. */
export function statusTone(status: string): BadgeTone {
  if (["completed", "approved", "script_approved", "evidence_approved", "ready"].includes(status)) return "success";
  if (["failed", "rejected", "cancelled", "script_rejected"].includes(status)) return "danger";
  if (["awaiting_review", "awaiting_script_approval", "awaiting_procedure_review", "cancel_requested", "queued", "dispatch_pending"].includes(status)) return "warning";
  if (["running", "verifying", "processing", "submitted_to_comfyui", "transcribing", "analyzing_scenes", "drafting_script", "synthesizing_audio", "mixing_audio", "verifying_artifact"].includes(status)) return "info";
  return "neutral";
}

export function humanizeStatus(status: string): string {
  return status.replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase());
}

export interface AvatarProps extends HTMLAttributes<HTMLDivElement> {
  src?: string;
  name?: string;
  size?: "xs" | "sm" | "md" | "lg";
}

export function Avatar({ src, name = "", size = "md", className = "", ...props }: AvatarProps) {
  const initials = name.split(/\s+/).filter(Boolean).map((part) => part[0]).join("").toUpperCase().slice(0, 2) || "?";
  return (
    <div className={`ovf-avatar ovf-avatar-${size}${className ? ` ${className}` : ""}`} {...props}>
      {src ? <img src={src} alt="" /> : <span aria-hidden="true">{initials}</span>}
      <span className="sr-only">{name}</span>
    </div>
  );
}

export function Divider({ className = "", ...props }: HTMLAttributes<HTMLHRElement>) {
  return <hr className={`ovf-divider${className ? ` ${className}` : ""}`} {...props} />;
}

export interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  tone?: "neutral" | "error";
}

export function EmptyState({ icon, title, description, action, tone = "neutral" }: EmptyStateProps) {
  return (
    <div className={`ovf-empty-state ovf-empty-${tone}`} role={tone === "error" ? "alert" : undefined}>
      {icon && <span className="ovf-empty-icon" aria-hidden="true">{icon}</span>}
      <p className="ovf-empty-title">{title}</p>
      {description && <p className="ovf-empty-description">{description}</p>}
      {action && <div className="ovf-empty-action">{action}</div>}
    </div>
  );
}

/** Human-readable diagnostic for any failed request. Technical text stays in `details`. */
export interface ErrorNoticeProps {
  title: string;
  error: unknown;
  onRetry?: () => void;
  technical?: string;
}

export function errorDetails(error: unknown): { status: number; message: string } {
  const candidate = error as { status?: number; message?: string } | null;
  const status = typeof candidate?.status === "number" ? candidate.status : 0;
  const message = error instanceof Error ? error.message
    : typeof candidate?.message === "string" ? candidate.message
      : String(error ?? "Unknown error");
  return { status, message };
}

export function ErrorNotice({ title, error, onRetry, technical }: ErrorNoticeProps) {
  const { status, message } = errorDetails(error);
  const explanation = status === 401 ? "Your session ended. Sign in again to continue."
    : status === 403 ? "You do not have permission to view this. Ask a project owner for access."
      : status === 404 ? "The request reached the server, but this item was not found for this project."
        : status === 0 ? "The backend did not respond. Check that the service is running and connected."
          : status >= 500 ? "The server reported a problem. The details below may help an operator."
            : "The request was rejected.";
  return (
    <div className="ovf-error-notice" role="alert">
      <div className="ovf-error-copy">
        <strong>{title}</strong>
        <span>{explanation}</span>
        {onRetry && <button type="button" className="ovf-button ovf-button-secondary ovf-button-sm" onClick={onRetry}>Retry</button>}
      </div>
      <details className="ovf-error-technical">
        <summary>Diagnostics</summary>
        <p className="ovf-mono">HTTP {status || "—"} · {message}</p>
        {technical && <pre className="ovf-mono">{technical}</pre>}
      </details>
    </div>
  );
}
