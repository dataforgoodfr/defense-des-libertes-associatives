import type { ComponentProps } from "react";

export const fieldClass =
  "rounded-sm bg-surface px-3 py-2 text-p1 text-foreground placeholder:text-placeholder focus:outline-2 focus:outline-offset-2 focus:outline-primary";

type FieldProps = ComponentProps<"input"> & { label: string };

export function Field({ label, className = "", ...props }: FieldProps) {
  return (
    <label className="flex flex-col gap-1">
      <span className="px-3 text-p2 text-foreground-inverse">{label}</span>
      <input className={`${fieldClass} ${className}`} {...props} />
    </label>
  );
}
