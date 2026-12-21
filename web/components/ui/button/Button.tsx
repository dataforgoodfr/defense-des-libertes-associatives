import type { ComponentProps } from "react";
import { ArrowRight } from "../../icons/ArrowRight";

const variants = {
  primary:
    "border-transparent bg-primary text-foreground hover:border-primary hover:bg-surface-inverse hover:text-foreground-inverse",
  secondary:
    "border-transparent bg-surface-inverse text-foreground-inverse hover:bg-primary hover:text-foreground",
  outline: "border-primary bg-surface-inverse text-foreground-inverse",
};

type ButtonProps = ComponentProps<"button"> & {
  variant?: keyof typeof variants;
  icon?: boolean;
};

export function Button({
  variant = "primary",
  icon = true,
  className = "",
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      className={`inline-flex cursor-pointer items-center gap-2.5 rounded-xl border px-5 py-2 text-p1 ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
      {icon && <ArrowRight />}
    </button>
  );
}
