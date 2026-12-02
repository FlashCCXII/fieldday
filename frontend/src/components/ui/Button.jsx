// src/components/ui/Button.jsx
//
// DESIGN.md, "Buttons": primary is an Ink fill with Page-coloured text,
// secondary a 1px Ink outline, 4px corners. One primary action per screen.
import React from "react";
import { Loader2 } from "lucide-react";
import { cn } from "../../utils/cn.js";

const VARIANTS = {
  primary: "bg-content text-canvas hover:bg-content/85 disabled:hover:bg-content",
  secondary: "border border-content text-content hover:bg-elevated",
  ghost: "text-muted hover:text-content hover:bg-elevated",
  danger: "bg-negative text-canvas hover:opacity-90",
};

const SIZES = {
  sm: "h-9 px-3 text-sm gap-1.5",
  // 44px: the minimum tap target
  md: "h-11 px-4 text-[0.9375rem] gap-2",
  lg: "h-12 px-5 text-base gap-2",
};

const Button = React.forwardRef(function Button(
  { variant = "primary", size = "md", loading = false, disabled, className, children, ...props },
  ref
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex items-center justify-center rounded font-semibold transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-50",
        VARIANTS[variant],
        SIZES[size],
        className
      )}
      {...props}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  );
});

export default Button;
