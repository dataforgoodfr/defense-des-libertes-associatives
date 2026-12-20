import type { ComponentProps } from "react";

type RadioProps = Omit<ComponentProps<"input">, "type"> & { label: string };

export function Radio({ label, className = "", ...props }: RadioProps) {
  return (
    <label
      className={`group inline-flex cursor-pointer items-center gap-2 text-p1 text-white-gray ${className}`}
    >
      <input type="radio" className="peer sr-only" {...props} />
      <span className="flex size-7 items-center justify-center rounded-full border-2 border-white-gray group-hover:*:opacity-100 peer-checked:*:opacity-100 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-yellow">
        <span className="size-5 rounded-full bg-white-gray opacity-0" />
      </span>
      {label}
    </label>
  );
}
