// src/components/ui/Spinner.jsx
import React from "react";
import { Loader2 } from "lucide-react";
import { cn } from "../../utils/cn.js";

export default function Spinner({ label, size = "md", className }) {
  const sizes = { sm: "h-4 w-4", md: "h-5 w-5", lg: "h-8 w-8" };
  return (
    <div className={cn("flex items-center gap-2.5 text-muted", className)} role="status">
      <Loader2 className={cn(sizes[size], "animate-spin")} aria-hidden="true" />
      {label ? <span className="text-sm">{label}</span> : null}
      <span className="sr-only">{label || "Loading"}</span>
    </div>
  );
}
