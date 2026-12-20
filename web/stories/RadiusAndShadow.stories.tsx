import preview from "../.storybook/preview";
import { tokens } from "./tokens";
import { useComputedValue } from "./useComputedValue";

const tailwindRadii = ["rounded-sm", "rounded-lg", "rounded-full"];

function Radius({
  label,
  className = "",
  radius,
}: {
  label: string;
  className?: string;
  radius?: string;
}) {
  const [ref, value] = useComputedValue<HTMLDivElement>(
    "border-top-left-radius",
  );
  return (
    <div>
      <div
        ref={ref}
        style={{ borderRadius: radius }}
        className={`h-20 w-32 border border-black-mauve ${className}`}
      />
      <code className="mt-2 block text-p3">
        {label} · {parseFloat(value) > 1000 ? "full" : value}
      </code>
    </div>
  );
}

function Shadow({ name }: { name: string }) {
  const [ref, shadow] = useComputedValue<HTMLDivElement>(`--shadow-${name}`);
  return (
    <div>
      <div
        ref={ref}
        style={{ boxShadow: `var(--shadow-${name})` }}
        className="h-20 w-32 rounded-card bg-white"
      />
      <code className="mt-2 block text-p3">
        shadow-{name} · {shadow}
      </code>
    </div>
  );
}

const meta = preview.meta({
  title: "Foundations/Radius and shadow",
  parameters: { layout: "padded" },
});

export const Radii = meta.story({
  render: () => (
    <div className="flex gap-6 p-6">
      {tailwindRadii.map((className) => (
        <Radius key={className} label={className} className={className} />
      ))}
      {tokens("radius").map((name) => (
        <Radius
          key={name}
          label={`rounded-${name}`}
          radius={`var(--radius-${name})`}
        />
      ))}
    </div>
  ),
});

export const Shadows = meta.story({
  render: () => (
    <div className="flex gap-6 p-6">
      {tokens("shadow").map((name) => (
        <Shadow key={name} name={name} />
      ))}
    </div>
  ),
});
