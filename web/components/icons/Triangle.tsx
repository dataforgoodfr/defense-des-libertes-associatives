import type { ComponentProps } from "react";

export function Triangle(props: ComponentProps<"svg">) {
  return (
    <svg
      width="20"
      height="14"
      viewBox="0 0 20 14"
      fill="currentColor"
      aria-hidden
      {...props}
    >
      <path d="M8.38403 13.0757C9.18452 14.066 10.6944 14.066 11.4949 13.0757L19.431 3.25724C20.4882 1.94936 19.5573 0 17.8756 0H2.00332C0.321618 0 -0.609257 1.94936 0.447891 3.25724L8.38403 13.0757Z" />
    </svg>
  );
}
