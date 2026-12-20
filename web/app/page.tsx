import { Button } from "../components/ui/Button";

const variants = [
  "text-only",
  "solid-yellow",
  "outline-yellow",
] as const;

export default function Home() {
  return (
    <main className="flex flex-col items-start gap-4 p-8">
      {variants.map((variant) => (
        <div key={variant} className="flex gap-4">
          <Button variant={variant}>{variant}</Button>
          <Button variant={variant} icon={false}>
            {variant}
          </Button>
        </div>
      ))}
    </main>
  );
}
