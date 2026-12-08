import { type ReactNode, useEffect, useRef, useCallback, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "./Button";
import { runtimeId } from "./runtimeId";

export interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
  /** When false, Escape and the backdrop do nothing (destructive flows may want a choice). */
  dismissable?: boolean;
}

function focusables(root: HTMLElement | null): HTMLElement[] {
  if (!root) return [];
  return Array.from(root.querySelectorAll<HTMLElement>(
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )).filter((element) => element.offsetParent !== null || element === document.activeElement);
}

/** Dialog with focus trap, initial focus, Escape to close and focus restoration. */
export function Modal({ isOpen, onClose, title, description, children, footer, size = "md", dismissable = true }: ModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);
  const titleId = useRef(`modal-title-${runtimeId()}`);

  useEffect(() => {
    if (!isOpen) return;
    restoreRef.current = document.activeElement as HTMLElement | null;
    const timer = setTimeout(() => {
      const first = focusables(dialogRef.current)[0];
      (first ?? dialogRef.current)?.focus();
    }, 0);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && dismissable) { event.stopPropagation(); onClose(); return; }
      if (event.key !== "Tab") return;
      const items = focusables(dialogRef.current);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", onKey, true);
      const previous = restoreRef.current;
      if (previous && typeof previous.focus === "function") previous.focus();
    };
  }, [isOpen, onClose, dismissable]);

  if (!isOpen) return null;
  const content = (
    <div className="ovf-modal-backdrop" onMouseDown={(event) => { if (dismissable && event.target === event.currentTarget) onClose(); }}>
      <div
        ref={dialogRef}
        className={`ovf-dialog ovf-dialog-${size}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId.current}
        tabIndex={-1}
      >
        <header className="ovf-dialog-head">
          <div>
            <h2 id={titleId.current}>{title}</h2>
            {description && <p>{description}</p>}
          </div>
          {dismissable && <button type="button" className="ovf-icon-button" aria-label="Close dialog" onClick={onClose}>✕</button>}
        </header>
        <div className="ovf-dialog-body">{children}</div>
        {footer && <footer className="ovf-dialog-footer">{footer}</footer>}
      </div>
    </div>
  );
  return typeof document === "undefined" ? content : createPortal(content, document.body);
}

export interface ConfirmDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "danger" | "primary";
  isLoading?: boolean;
}

export function ConfirmDialog({ isOpen, onClose, onConfirm, title, message, confirmLabel = "Confirm", cancelLabel = "Cancel", variant = "primary", isLoading = false }: ConfirmDialogProps) {
  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={title}
      size="sm"
      footer={<>
        <Button variant="ghost" onClick={onClose} disabled={isLoading}>{cancelLabel}</Button>
        <Button variant={variant === "danger" ? "danger" : "primary"} onClick={onConfirm} isLoading={isLoading}>{confirmLabel}</Button>
      </>}
    >
      <p className="ovf-dialog-copy">{message}</p>
    </Modal>
  );
}

export interface ToastData {
  id: string;
  title: string;
  message?: string;
  variant?: "default" | "success" | "warning" | "danger" | "info";
  action?: { label: string; onClick: () => void };
  duration?: number;
}

/** Minimal toast host. Toasts are polite live regions; errors also reach role=alert. */
export function ToastHost({ toasts, onDismiss }: { toasts: ToastData[]; onDismiss: (id: string) => void }) {
  return (
    <div className="ovf-toast-host" aria-live="polite">
      {toasts.map((toast) => (
        <Toast key={toast.id} {...toast} onClose={onDismiss} />
      ))}
    </div>
  );
}

function Toast({ id, title, message, variant = "default", action, onClose, duration = 6000 }: ToastData & { onClose: (id: string) => void }) {
  useEffect(() => {
    if (!duration) return;
    const timer = setTimeout(() => onClose(id), duration);
    return () => clearTimeout(timer);
  }, [id, duration, onClose]);
  return (
    <div className={`ovf-toast ovf-toast-${variant}`} role={variant === "danger" ? "alert" : "status"}>
      <div className="ovf-toast-copy">
        <strong>{title}</strong>
        {message && <span>{message}</span>}
      </div>
      {action && <button type="button" className="ovf-button ovf-button-ghost ovf-button-sm" onClick={action.onClick}>{action.label}</button>}
      <button type="button" className="ovf-icon-button ovf-icon-button-sm" aria-label="Dismiss notification" onClick={() => onClose(id)}>✕</button>
    </div>
  );
}

export function useToasts() {
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const dismiss = useCallback((id: string) => setToasts((list) => list.filter((item) => item.id !== id)), []);
  const push = useCallback((toast: Omit<ToastData, "id">) => {
    const id = `toast-${runtimeId()}`;
    setToasts((list) => [...list.slice(-3), { ...toast, id }]);
  }, []);
  return { toasts, push, dismiss };
}

export interface TooltipProps {
  content: ReactNode;
  children: ReactNode;
  position?: "top" | "bottom" | "left" | "right";
}

/** CSS-only tooltip: it never steals focus and works for keyboard users via :focus-within. */
export function Tooltip({ content, children, position = "top" }: TooltipProps) {
  return (
    <span className="ovf-tooltip" data-position={position}>
      {children}
      <span className="ovf-tooltip-bubble" role="tooltip">{content}</span>
    </span>
  );
}
