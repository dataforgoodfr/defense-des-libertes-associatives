import type { ComponentProps } from "react";
import { ArrowRight } from "../../icons/ArrowRight";

const variants = {
  "solid-black":
    "border-transparent bg-black-mauve text-white-gray hover:bg-yellow hover:text-black-mauve",
  "solid-yellow":
    "border-transparent bg-yellow text-black-mauve hover:border-yellow hover:bg-black-mauve hover:text-white-gray",
  "outline-yellow": "border-yellow bg-black-mauve text-white-gray",
};

type ButtonProps = ComponentProps<"button"> & {
  variant?: keyof typeof variants;
  icon?: boolean;
};

export function Button({
  variant = "solid-yellow",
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
