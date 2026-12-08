import { type InputHTMLAttributes, type TextareaHTMLAttributes, type SelectHTMLAttributes, type LabelHTMLAttributes, type ReactNode } from "react";
import { runtimeId } from "./runtimeId";

function ids(base: string, error?: string, helper?: string) {
  const safe = base || "field";
  return {
    fieldId: safe,
    errorId: error ? `${safe}-error` : undefined,
    helperId: helper ? `${safe}-helper` : undefined,
    describedBy: [error ? `${safe}-error` : undefined, helper ? `${safe}-helper` : undefined].filter(Boolean).join(" ") || undefined,
  };
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
  helperText?: string;
  leftElement?: ReactNode;
  rightElement?: ReactNode;
  suffix?: ReactNode;
}

export function Input({ label, error, helperText, leftElement, rightElement, suffix, className = "", id, ...props }: InputProps) {
  const { fieldId, errorId, helperId, describedBy } = ids(id ?? label?.toLowerCase().replace(/\s+/g, "-") ?? "", error, helperText);
  return (
    <div className={`ovf-field${className ? ` ${className}` : ""}`}>
      {label && <label htmlFor={fieldId}>{label}</label>}
      <div className="ovf-input-wrap">
        {leftElement && <span className="ovf-input-affix start" aria-hidden="true">{leftElement}</span>}
        <input
          id={fieldId}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={describedBy}
          className={`ovf-input${leftElement ? " has-start" : ""}${rightElement || suffix ? " has-end" : ""}`}
          {...props}
        />
        {(rightElement || suffix) && <span className="ovf-input-affix end" aria-hidden="true">{rightElement ?? suffix}</span>}
      </div>
      {error && <p id={errorId} className="ovf-field-error" role="alert">{error}</p>}
      {helperText && !error && <p id={helperId} className="ovf-field-help">{helperText}</p>}
    </div>
  );
}

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  error?: string;
  helperText?: string;
  counter?: boolean;
}

export function Textarea({ label, error, helperText, counter, className = "", id, maxLength, value, ...props }: TextareaProps) {
  const { fieldId, errorId, helperId, describedBy } = ids(id ?? label?.toLowerCase().replace(/\s+/g, "-") ?? "", error, helperText);
  const length = typeof value === "string" ? value.length : undefined;
  return (
    <div className={`ovf-field${className ? ` ${className}` : ""}`}>
      {label && (
        <div className="ovf-field-label-row">
          <label htmlFor={fieldId}>{label}</label>
          {counter && maxLength !== undefined && <span className="ovf-field-counter">{length ?? 0}/{maxLength}</span>}
        </div>
      )}
      <textarea
        id={fieldId}
        maxLength={maxLength}
        value={value}
        aria-invalid={error ? "true" : undefined}
        aria-describedby={describedBy}
        className="ovf-textarea"
        {...props}
      />
      {error && <p id={errorId} className="ovf-field-error" role="alert">{error}</p>}
      {helperText && !error && <p id={helperId} className="ovf-field-help">{helperText}</p>}
    </div>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  error?: string;
  helperText?: string;
  options: SelectOption[];
  placeholder?: string;
}

export function Select({ label, error, helperText, options, placeholder, className = "", id, value, ...props }: SelectProps) {
  const { fieldId, errorId, helperId, describedBy } = ids(id ?? label?.toLowerCase().replace(/\s+/g, "-") ?? "", error, helperText);
  return (
    <div className={`ovf-field${className ? ` ${className}` : ""}`}>
      {label && <label htmlFor={fieldId}>{label}</label>}
      <div className="ovf-select-wrap">
        <select
          id={fieldId}
          value={value}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={describedBy}
          className="ovf-select"
          {...props}
        >
          {placeholder && <option value="">{placeholder}</option>}
          {options.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>
          ))}
        </select>
      </div>
      {error && <p id={errorId} className="ovf-field-error" role="alert">{error}</p>}
      {helperText && !error && <p id={helperId} className="ovf-field-help">{helperText}</p>}
    </div>
  );
}

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: ReactNode;
  description?: string;
}

export function Checkbox({ label, description, className = "", id, ...props }: CheckboxProps) {
  const fieldId = id ?? `check-${runtimeId()}`;
  return (
    <label className={`ovf-checkbox${className ? ` ${className}` : ""}`} htmlFor={fieldId}>
      <input id={fieldId} type="checkbox" {...props} />
      <span className="ovf-checkbox-box" aria-hidden="true" />
      <span className="ovf-checkbox-copy">
        <span>{label}</span>
        {description && <span className="ovf-checkbox-help">{description}</span>}
      </span>
    </label>
  );
}

export interface LabelProps extends LabelHTMLAttributes<HTMLLabelElement> {
  children: ReactNode;
}

export function Label({ children, className = "", ...props }: LabelProps) {
  return <label className={`ovf-label${className ? ` ${className}` : ""}`} {...props}>{children}</label>;
}
