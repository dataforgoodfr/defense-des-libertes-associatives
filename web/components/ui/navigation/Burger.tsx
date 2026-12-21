import type { ComponentProps } from "react";

type BurgerProps = ComponentProps<"button"> & { open?: boolean };

const bar = "h-1 bg-current transition-all duration-300";

export function Burger({ open = false, className = "", ...props }: BurgerProps) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={open ? "Fermer le menu" : "Ouvrir le menu"}
      className={`group flex h-7 w-10 cursor-pointer flex-col items-end justify-between text-primary ${className}`}
      {...props}
    >
      <span className={`${bar} w-10 ${open ? "translate-y-3 rotate-45" : ""}`} />
      <span className={`${bar} ${open ? "w-10 opacity-0" : "w-6 group-hover:w-10"}`} />
      <span className={`${bar} w-10 ${open ? "-translate-y-3 -rotate-45" : ""}`} />
    </button>
  );
}
