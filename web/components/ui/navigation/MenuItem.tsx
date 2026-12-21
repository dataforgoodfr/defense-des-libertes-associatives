import Link from "next/link";
import type { ComponentProps } from "react";
import { ArrowRight } from "../../icons/ArrowRight";

type MenuItemProps = ComponentProps<typeof Link> & { title: string };

export function MenuItem({ title, children, className = "", ...props }: MenuItemProps) {
  return (
    <Link
      className={`group flex items-center gap-10 rounded-card border border-foreground-inverse bg-surface-inverse px-5 py-3 text-foreground-inverse lg:border-transparent lg:bg-surface lg:text-foreground lg:hover:border-foreground-inverse lg:hover:bg-surface-inverse lg:hover:text-foreground-inverse ${className}`}
      {...props}
    >
      <span className="flex flex-col gap-2">
        <span className="text-h3">{title}</span>
        <span className="text-p1">{children}</span>
      </span>
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-foreground lg:opacity-0 lg:group-hover:opacity-100">
        <ArrowRight />
      </span>
    </Link>
  );
}
