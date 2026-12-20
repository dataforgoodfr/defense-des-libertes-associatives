import Link from "next/link";
import type { ComponentProps } from "react";
import { ArrowRight } from "../../icons/ArrowRight";

type MenuItemProps = ComponentProps<typeof Link> & { title: string };

export function MenuItem({ title, children, className = "", ...props }: MenuItemProps) {
  return (
    <Link
      className={`group flex items-center gap-10 rounded-card border border-white-gray bg-black-mauve px-5 py-3 text-white-gray lg:border-transparent lg:bg-white-gray lg:text-black-mauve lg:hover:border-white-gray lg:hover:bg-black-mauve lg:hover:text-white-gray ${className}`}
      {...props}
    >
      <span className="flex flex-col gap-2">
        <span className="text-h3">{title}</span>
        <span className="text-p1">{children}</span>
      </span>
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-yellow text-black-mauve lg:opacity-0 lg:group-hover:opacity-100">
        <ArrowRight />
      </span>
    </Link>
  );
}
