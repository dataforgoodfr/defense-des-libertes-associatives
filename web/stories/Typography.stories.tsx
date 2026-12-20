import preview from "../.storybook/preview";
import { tokens } from "./tokens";
import { useComputedValue } from "./useComputedValue";

function Line({ name }: { name: string }) {
  const [ref, size] = useComputedValue<HTMLParagraphElement>("font-size");
  return (
    <div>
      <code className="text-p3">
        text-{name} · {size}
      </code>
      <p
        ref={ref}
        style={{
          fontSize: `var(--text-${name})`,
          lineHeight: `var(--text-${name}--line-height)`,
          fontWeight: `var(--text-${name}--font-weight, 400)`,
        }}
      >
        Halte aux atteintes à la liberté culturelle !
      </p>
    </div>
  );
}

const meta = preview.meta({
  title: "Foundations/Typography",
  parameters: { layout: "padded" },
});

export const Styles = meta.story({
  render: () => (
    <div className="flex flex-col gap-6 p-6">
      {tokens("text").map((name) => (
        <Line key={name} name={name} />
      ))}
    </div>
  ),
});
