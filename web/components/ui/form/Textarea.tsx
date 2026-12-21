import type { ComponentProps } from "react";
import { fieldClass } from "./Field";

type TextareaProps = ComponentProps<"textarea"> & { label: string };

export function Textarea({ label, className = "", ...props }: TextareaProps) {
  return (
    <label className="flex flex-col gap-1">
      <span className="px-3 text-p2 text-foreground-inverse">{label}</span>
      <textarea rows={3} className={`${fieldClass} ${className}`} {...props} />
    </label>
  );
}
