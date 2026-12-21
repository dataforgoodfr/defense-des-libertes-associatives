import type { ComponentProps } from "react";
import { Check } from "../../icons/Check";

type ChipProps = ComponentProps<"button"> & { checked?: boolean };

export function Chip({ checked = false, className = "", children, ...props }: ChipProps) {
  return (
    <button
      type="button"
      aria-pressed={checked}
      className={`inline-flex cursor-pointer items-center gap-3 rounded-full border border-foreground px-3 py-1 text-p2 ${checked ? "bg-surface-inverse text-foreground-inverse" : ""} ${className}`}
      {...props}
    >
      {children}
      {checked && <Check />}
    </button>
  );
}
