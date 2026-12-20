import type { ComponentProps } from "react";

export function Triangle(props: ComponentProps<"svg">) {
  return (
    <svg
      width="28"
      height="20"
      viewBox="0 0 28 20"
      fill="currentColor"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinejoin="round"
      aria-hidden
      {...props}
    >
      <path d="M1 1H27L14 19Z" />
    </svg>
  );
}
