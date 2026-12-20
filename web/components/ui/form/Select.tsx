import type { ComponentProps } from "react";
import { ArrowTri } from "../../icons/ArrowTri";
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
      <span className="px-3 text-p2 text-white-gray">{label}</span>
      <span className="relative">
        <select
          required
          defaultValue=""
          className={`${fieldClass} h-10.75 w-full appearance-none pr-12 invalid:text-light-gray [&>option]:text-black-mauve ${className}`}
          {...props}
        >
          <option value="" disabled>
            {placeholder}
          </option>
          {children}
        </select>
        <ArrowTri className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-black-mauve" />
      </span>
    </label>
  );
}
