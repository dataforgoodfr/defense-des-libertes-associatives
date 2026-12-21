import { definePreview } from "@storybook/nextjs-vite";
import { hostGrotesk } from "../app/fonts";
import "./storybook.css";

document.documentElement.classList.add(hostGrotesk.variable);

export default definePreview({
  addons: [],
  parameters: { layout: "centered" },
});
