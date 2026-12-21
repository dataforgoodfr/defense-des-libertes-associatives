import { useState } from "react";
import preview from "../../../.storybook/preview";
import { Pagination } from "./Pagination";

function Demo({ pageCount }: { pageCount: number }) {
  const [page, setPage] = useState(1);
  return (
    <div
      onClick={(event) => {
        const link = (event.target as HTMLElement).closest("a");
        if (!link) return;
        event.preventDefault();
        setPage(Number(new URL(link.href).searchParams.get("page")));
      }}
    >
      <Pagination page={Math.min(page, pageCount)} pageCount={pageCount} href={(n) => `?page=${n}`} />
    </div>
  );
}

const meta = preview.meta({
  title: "Components/Pagination",
  argTypes: { page: { table: { disable: true } }, href: { table: { disable: true } } },
});

export const Default = meta.story({
  args: { pageCount: 12 },
  render: ({ pageCount }) => <Demo pageCount={pageCount} />,
});
