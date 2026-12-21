import preview from "../../../.storybook/preview";
import { Button } from "./Button";

const meta = preview.meta({
  title: "Components/Button",
  component: Button,
  args: { children: "Consulter la carte" },
});

export const Default = meta.story({ args: { icon: false } });
