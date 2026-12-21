import type { ComponentProps } from "react";

export function Sort(props: ComponentProps<"svg">) {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <path
        d="M5.11111 3V17M2 6.11111L5.11111 3L8.22222 6.11111M14.4444 17V3M11.3333 13.8889L14.4444 17L17.5556 13.8889"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
