import Image from "next/image";
import type { ComponentType } from "react";
import preview from "../.storybook/preview";

const components = Object.values(
  import.meta.glob<Record<string, ComponentType>>("../components/icons/*.tsx", { eager: true }),
).flatMap((module) => Object.entries(module));

const files = Object.keys(import.meta.glob("../public/icons/*.svg", { query: "?url" })).map(
  (path) => path.split("/").pop() as string,
);

function Tile({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="flex h-24 items-center justify-center rounded-card bg-surface-inverse text-foreground-inverse">
        {children}
      </div>
      <p className="mt-2 text-p3">{label}</p>
    </div>
  );
}

const meta = preview.meta({
  title: "Foundations/Icons",
  parameters: { layout: "padded" },
});

export const Gallery = meta.story({
  render: () => (
    <div className="p-6">
      <h2 className="text-h3">Composants</h2>
      <p className="mb-4 text-p2">Prennent la couleur du texte autour (components/icons).</p>
      <div className="grid grid-cols-4 gap-6">
        {components.map(([name, Icon]) => (
          <Tile key={name} label={name}>
            <Icon />
          </Tile>
        ))}
      </div>
      <h2 className="mt-10 text-h3">Fichiers SVG</h2>
      <p className="mb-4 text-p2">Couleur fixe (public/icons).</p>
      <div className="grid grid-cols-4 gap-6">
        {files.map((file) => (
          <Tile key={file} label={`/icons/${file}`}>
            <Image src={`/icons/${file}`} alt="" width={60} height={60} className="h-auto w-auto" />
          </Tile>
        ))}
      </div>
    </div>
  ),
});
