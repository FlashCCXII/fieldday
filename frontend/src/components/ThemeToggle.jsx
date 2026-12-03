// src/components/ThemeToggle.jsx
import React from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "../contexts/ThemeContext.jsx";
import { cn } from "../utils/cn.js";

const OPTIONS = [
  { value: "light", icon: Sun, label: "Light" },
  { value: "dark", icon: Moon, label: "Dark" },
  { value: "system", icon: Monitor, label: "System" },
];

export default function ThemeToggle() {
  const { theme, setTheme } = useTheme();

  return (
    <div
      role="radiogroup"
      aria-label="Color theme"
      className="inline-flex items-center overflow-hidden rounded border border-content"
    >
      {OPTIONS.map(({ value, icon: Icon, label }) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={theme === value}
          aria-label={`${label} theme`}
          title={`${label} theme`}
          onClick={() => setTheme(value)}
          className={cn(
            "inline-flex h-11 w-11 items-center justify-center transition-colors [&+&]:border-l [&+&]:border-content",
            theme === value
              ? "bg-content text-canvas"
              : "text-muted hover:bg-elevated hover:text-content"
          )}
        >
          <Icon className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
