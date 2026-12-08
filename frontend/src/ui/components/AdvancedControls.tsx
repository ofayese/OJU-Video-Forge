import { type ReactNode } from "react";

export interface ProgressProps {
  value: number;
  max?: number;
  min?: number;
  variant?: "default" | "success" | "warning" | "danger";
  size?: "sm" | "md" | "lg";
  showLabel?: boolean;
  label?: string;
  indeterminate?: boolean;
  striped?: boolean;
  animated?: boolean;
}

/** A bar for measured progress only. Callers must never invent a percentage. */
export function Progress({
  value, max = 100, min = 0, variant = "default", size = "md",
  showLabel = false, label, indeterminate = false, striped = false, animated = false,
}: ProgressProps) {
  const percentage = indeterminate ? 0 : Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100));
  const bar = variant === "success" ? "var(--color-accent-success)"
    : variant === "warning" ? "var(--color-accent-warning)"
      : variant === "danger" ? "var(--color-accent-danger)"
        : "var(--color-accent-primary)";
  const height = size === "sm" ? "4px" : size === "lg" ? "12px" : "8px";

  return (
    <div className="ovf-progress" aria-label={label} aria-live="polite">
      {(showLabel || label) && (
        <div className="ovf-progress-head">
          <span>{label || "Progress"}</span>
          <span className="ovf-mono">{indeterminate ? "In progress" : `${Math.round(percentage)}%`}</span>
        </div>
      )}
      <div
        role="progressbar"
        aria-valuenow={indeterminate ? undefined : value}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-label={label}
        className={`ovf-progress-track${indeterminate ? " is-indeterminate" : ""}`}
        style={{ height }}
      >
        <div
          className={`ovf-progress-fill${striped ? " is-striped" : ""}${animated ? " is-animated" : ""}`}
          style={{ width: indeterminate ? "100%" : `${percentage}%`, background: bar }}
        />
      </div>
    </div>
  );
}

export interface SliderProps {
  id?: string;
  label?: string;
  min?: number;
  max?: number;
  step?: number;
  value: number;
  onChange: (value: number) => void;
  marks?: Array<{ value: number; label: string }>;
  disabled?: boolean;
  format?: (value: number) => string;
}

export function Slider({ label, min = 0, max = 100, step = 1, value, onChange, marks, disabled = false, id, format }: SliderProps) {
  const sliderId = id || label?.toLowerCase().replace(/\s+/g, "-");
  const percentage = max === min ? 0 : ((value - min) / (max - min)) * 100;
  return (
    <div className="ovf-slider" style={{ width: "100%" }}>
      {label && (
        <label htmlFor={sliderId} className="ovf-slider-head">
          <span>{label}</span>
          <span className="ovf-mono">{format ? format(value) : value}</span>
        </label>
      )}
      <div className="ovf-slider-track">
        <div className="ovf-slider-rail"><div className="ovf-slider-fill" style={{ width: `${percentage}%` }} /></div>
        <div className="ovf-slider-thumb" style={{ left: `${percentage}%` }} aria-hidden="true" />
        <input
          id={sliderId}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          disabled={disabled}
          onChange={(event) => onChange(Number(event.target.value))}
        />
      </div>
      {marks && marks.length > 0 && (
        <div className="ovf-slider-marks" aria-hidden="true">
          {marks.map((mark) => <span key={mark.value}>{mark.label}</span>)}
        </div>
      )}
    </div>
  );
}

export interface SwitchProps {
  id?: string;
  label?: string;
  description?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  size?: "sm" | "md" | "lg";
}

export function Switch({ label, description, checked, onChange, disabled = false, size = "md", id }: SwitchProps) {
  const switchId = id || label?.toLowerCase().replace(/\s+/g, "-");
  return (
    <label className={`ovf-switch ovf-switch-${size}${disabled ? " is-disabled" : ""}`} htmlFor={switchId}>
      <span className="ovf-switch-control">
        <input
          id={switchId}
          type="checkbox"
          checked={checked}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span className="ovf-switch-track" aria-hidden="true"><span className="ovf-switch-thumb" /></span>
      </span>
      {(label || description) && (
        <span className="ovf-switch-copy">
          {label && <span className="ovf-switch-label">{label}</span>}
          {description && <span className="ovf-switch-help">{description}</span>}
        </span>
      )}
    </label>
  );
}

export interface SegmentedControlProps<T extends string> {
  value: T;
  onChange: (value: T) => void;
  options: Array<{ value: T; label: ReactNode; icon?: ReactNode; disabled?: boolean }>;
  label: string;
  size?: "sm" | "md";
}

/** Mutually exclusive view or mode switch with roving arrow-key focus. */
export function SegmentedControl<T extends string>({ value, onChange, options, label, size = "md" }: SegmentedControlProps<T>) {
  return (
    <div className={`ovf-segmented ovf-segmented-${size}`} role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className="ovf-segmented-item"
          aria-pressed={option.value === value}
          disabled={option.disabled}
          onClick={() => onChange(option.value)}
        >
          {option.icon && <span aria-hidden="true">{option.icon}</span>}
          <span>{option.label}</span>
        </button>
      ))}
    </div>
  );
}

export interface SelectableCardProps {
  isSelected: boolean;
  onSelect: () => void;
  children: ReactNode;
  disabled?: boolean;
  variant?: "default" | "outlined";
  describedBy?: string;
}

export function SelectableCard({ isSelected, onSelect, children, disabled = false, variant = "default", describedBy }: SelectableCardProps) {
  return (
    <button
      type="button"
      className={`ovf-selectable-card ovf-selectable-card-${variant}${isSelected ? " is-selected" : ""}`}
      onClick={() => !disabled && onSelect()}
      disabled={disabled}
      aria-pressed={isSelected}
      aria-describedby={describedBy}
    >
      {children}
    </button>
  );
}

export interface FileDropZoneProps {
  onFiles: (files: FileList) => void;
  accept?: string;
  multiple?: boolean;
  disabled?: boolean;
  children?: ReactNode;
  label?: string;
  description?: string;
}

export function FileDropZone({ onFiles, accept, multiple = false, disabled = false, children, label = "Drop files here or browse", description }: FileDropZoneProps) {
  return (
    <label className={`ovf-dropzone${disabled ? " is-disabled" : ""}`}>
      <input
        type="file"
        accept={accept}
        multiple={multiple}
        disabled={disabled}
        onChange={(event) => {
          if (event.target.files && event.target.files.length > 0) onFiles(event.target.files);
          event.target.value = "";
        }}
      />
      {children || (
        <>
          <span className="ovf-dropzone-label">{label}</span>
          {description && <span className="ovf-dropzone-help">{description}</span>}
        </>
      )}
    </label>
  );
}
