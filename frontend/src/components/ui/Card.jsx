// src/components/ui/Card.jsx
import React from "react";
import { cn } from "../../utils/cn.js";

export default function Card({ as: Tag = "div", className, children, ...props }) {
  return (
    <Tag
      className={cn("rounded-card border border-line bg-surface", className)}
      {...props}
    >
      {children}
    </Tag>
  );
}

export function CardHeader({ title, description, actions, className }) {
  return (
    <div className={cn("flex items-start justify-between gap-4 px-5 pt-4", className)}>
      <div>
        <h2 className="text-base font-semibold tracking-tight text-content">{title}</h2>
        {description ? <p className="mt-0.5 text-sm text-muted">{description}</p> : null}
      </div>
      {actions}
    </div>
  );
}

export function CardBody({ className, children }) {
  return <div className={cn("p-5", className)}>{children}</div>;
}
