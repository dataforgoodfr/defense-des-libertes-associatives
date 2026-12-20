import { definePreview } from "@storybook/nextjs-vite";
import { Host_Grotesk } from "next/font/google";
import "./storybook.css";

const hostGrotesk = Host_Grotesk({
  variable: "--font-host-grotesk",
  subsets: ["latin"],
});

document.documentElement.classList.add(hostGrotesk.variable);

export default definePreview({
  addons: [],
  parameters: { layout: "centered" },
});
