import type { ComponentProps } from "react";

export const fieldClass =
  "rounded-sm bg-white-gray px-3 py-2 text-p1 text-black-mauve placeholder:text-light-gray focus:outline-2 focus:outline-offset-2 focus:outline-yellow";

type FieldProps = ComponentProps<"input"> & { label: string };

export function Field({ label, className = "", ...props }: FieldProps) {
  return (
    <label className="flex flex-col gap-1">
      <span className="px-3 text-p2 text-white-gray">{label}</span>
      <input className={`${fieldClass} ${className}`} {...props} />
    </label>
  );
}
