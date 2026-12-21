import { useState } from "react";
import preview from "../../../.storybook/preview";
import { Toggle } from "./Toggle";

const options = [
  { value: "map", label: "Vue Carte" },
  { value: "list", label: "Vue Liste" },
];

function Demo() {
  const [value, setValue] = useState("map");
  return <Toggle options={options} value={value} onChange={setValue} />;
}

const meta = preview.meta({ title: "Components/Toggle", component: Toggle });

export const Default = meta.story({ render: () => <Demo /> });
