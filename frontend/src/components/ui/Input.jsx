// src/components/ui/Input.jsx
import React, { useId } from "react";
import { cn } from "../../utils/cn.js";

const Input = React.forwardRef(function Input(
  { label, error, hint, className, id, ...props },
  ref
) {
  const generatedId = useId();
  const inputId = id || generatedId;
  const errorId = `${inputId}-error`;
  const hintId = `${inputId}-hint`;

  return (
    <div className="w-full">
      {label ? (
        <label htmlFor={inputId} className="mb-1.5 block text-sm font-semibold text-content">
          {label}
        </label>
      ) : null}
      <input
        ref={ref}
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={cn(error ? errorId : null, hint ? hintId : null) || undefined}
        className={cn(
          // 44px tall, 16px text (no zoom on phones), an Ink edge (DESIGN.md, "Shape").
          "h-11 w-full rounded border bg-canvas px-3 text-base text-content transition-colors",
          "placeholder:text-subtle",
          error ? "border-negative" : "border-content",
          "disabled:cursor-not-allowed disabled:opacity-50",
          className
        )}
        {...props}
      />
      {hint && !error ? (
        <p id={hintId} className="mt-1.5 text-xs text-subtle">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="mt-1.5 text-xs text-negative">
          {error}
        </p>
      ) : null}
    </div>
  );
});

export default Input;
