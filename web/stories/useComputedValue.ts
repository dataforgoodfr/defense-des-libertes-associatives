import { useCallback, useState } from "react";

export function useComputedValue<T extends HTMLElement>(property: string) {
  const [value, setValue] = useState("");
  const ref = useCallback(
    (element: T | null) => {
      if (element) {
        setValue(getComputedStyle(element).getPropertyValue(property).trim());
      }
    },
    [property],
  );
  return [ref, value] as const;
}
