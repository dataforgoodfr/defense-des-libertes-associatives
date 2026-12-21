import preview from "../.storybook/preview";
import { colorTokens } from "./tokens";
import { useComputedValue } from "./useComputedValue";

function toHex(rgb: string) {
  const channels = rgb.match(/\d+/g)?.slice(0, 3) ?? [];
  if (channels.length < 3) return "";
  return `#${channels.map((c) => Number(c).toString(16).padStart(2, "0")).join("")}`.toUpperCase();
}

function Swatch({ name, alias }: { name: string; alias?: string }) {
  const [ref, color] = useComputedValue<HTMLDivElement>("background-color");
  return (
    <div>
      <div
        ref={ref}
        style={{ backgroundColor: `var(--color-${name})` }}
        className="h-20 rounded-card border border-foreground/10"
      />
      <p className="mt-2 text-p2">{name}</p>
      <code className="text-p3">
        bg-{name} · {toHex(color)}
      </code>
      {alias && <p className="text-p3 text-muted">→ {alias}</p>}
    </div>
  );
}

const meta = preview.meta({
  title: "Foundations/Colors",
  parameters: { layout: "padded" },
});

function Grid({ tokens }: { tokens: ReturnType<typeof colorTokens> }) {
  return (
    <div className="grid grid-cols-3 gap-6 p-6">
      {tokens.map((token) => (
        <Swatch key={token.name} {...token} />
      ))}
    </div>
  );
}

export const Palette = meta.story({
  render: () => <Grid tokens={colorTokens().filter((token) => !token.alias)} />,
});

export const Usage = meta.story({
  render: () => <Grid tokens={colorTokens().filter((token) => token.alias)} />,
});
