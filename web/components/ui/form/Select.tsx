import type { ComponentProps } from "react";
import { Triangle } from "../../icons/Triangle";
import { fieldClass } from "./Field";

type SelectProps = ComponentProps<"select"> & {
  label: string;
  placeholder: string;
};

export function Select({
  label,
  placeholder,
  className = "",
  children,
  ...props
}: SelectProps) {
  return (
    <label className="flex flex-col gap-1">
      <span className="px-3 text-p2 text-foreground-inverse">{label}</span>
      <span className="relative">
        <select
          defaultValue=""
          className={`${fieldClass} h-10.75 w-full appearance-none pr-10 has-[option[value=""]:checked]:text-placeholder [&>option]:text-foreground ${className}`}
          {...props}
        >
          <option value="" disabled>
            {placeholder}
          </option>
          {children}
        </select>
        <Triangle className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-foreground" />
      </span>
    </label>
  );
}
