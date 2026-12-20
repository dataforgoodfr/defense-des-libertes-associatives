import preview from "../../../.storybook/preview";
import { Chip } from "./Chip";

const meta = preview.meta({
  title: "Components/Chip",
  component: Chip,
  args: { children: "Théâtre", checked: true },
});

export const Default = meta.story();
