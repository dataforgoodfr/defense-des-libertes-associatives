/// <reference types="vite/client" />

import css from "../app/globals.css?raw";

export function tokens(prefix: string) {
  return [...css.matchAll(new RegExp(`^\\s*--${prefix}-([a-z0-9-]+):`, "gm"))]
    .map((match) => match[1])
    .filter((name) => !name.includes("--"));
}
