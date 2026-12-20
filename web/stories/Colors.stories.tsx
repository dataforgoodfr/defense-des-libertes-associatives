import preview from "../.storybook/preview";
import { tokens } from "./tokens";
import { useComputedValue } from "./useComputedValue";

function toHex(rgb: string) {
  const channels = rgb.match(/\d+/g)?.slice(0, 3) ?? [];
  if (channels.length < 3) return "";
  return `#${channels.map((c) => Number(c).toString(16).padStart(2, "0")).join("")}`.toUpperCase();
}

function Swatch({ name }: { name: string }) {
  const [ref, color] = useComputedValue<HTMLDivElement>("background-color");
  return (
    <div>
      <div
        ref={ref}
        style={{ backgroundColor: `var(--color-${name})` }}
        className="h-20 rounded-card border border-black-mauve/10"
      />
      <p className="mt-2 text-p2">{name}</p>
      <code className="text-p3">
        bg-{name} · {toHex(color)}
      </code>
    </div>
  );
}

const meta = preview.meta({
  title: "Foundations/Colors",
  parameters: { layout: "padded" },
});

export const Palette = meta.story({
  render: () => (
    <div className="grid grid-cols-3 gap-6 p-6">
      {tokens("color").map((name) => (
        <Swatch key={name} name={name} />
      ))}
    </div>
  ),
});
