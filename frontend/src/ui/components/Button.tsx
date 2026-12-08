import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary = one per view; secondary = supporting; ghost = tertiary; danger = destructive. */
  variant?: "primary" | "secondary" | "ghost" | "danger" | "outline";
  size?: "sm" | "md" | "lg";
  isLoading?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
  fullWidth?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = "primary",
      size = "md",
      isLoading = false,
      leftIcon,
      rightIcon,
      fullWidth = false,
      children,
      className = "",
      disabled,
      type = "button",
      ...props
    },
    ref,
  ) => {
    const isDisabled = disabled || isLoading;
    return (
      <button
        ref={ref}
        type={type}
        className={`ovf-button ovf-button-${variant} ovf-button-${size}${fullWidth ? " is-full" : ""}${className ? ` ${className}` : ""}`}
        disabled={isDisabled}
        aria-busy={isLoading || undefined}
        {...props}
      >
        {isLoading ? (
          <span className="ovf-button-loading">
            <span className="ovf-spinner" aria-hidden="true" />
            <span>{children ?? "Working"}</span>
          </span>
        ) : (
          <>
            {leftIcon && <span className="ovf-button-icon" aria-hidden="true">{leftIcon}</span>}
            {children}
            {rightIcon && <span className="ovf-button-icon" aria-hidden="true">{rightIcon}</span>}
          </>
        )}
      </button>
    );
  },
);

Button.displayName = "Button";

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  icon: ReactNode;
  variant?: "ghost" | "secondary" | "danger";
  size?: "sm" | "md";
}

/** Square icon-only action. `label` is the accessible name and the tooltip text. */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ label, icon, variant = "ghost", size = "md", className = "", type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={`ovf-icon-button ovf-icon-button-${variant} ovf-icon-button-${size}${className ? ` ${className}` : ""}`}
      aria-label={label}
      title={label}
      {...props}
    >
      {icon}
    </button>
  ),
);

IconButton.displayName = "IconButton";
