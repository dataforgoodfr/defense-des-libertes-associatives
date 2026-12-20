import Link from "next/link";
import { ArrowRight } from "../../icons/ArrowRight";

type PaginationProps = {
  page: number;
  pageCount: number;
  href: (page: number) => string;
};

function range(from: number, to: number) {
  return Array.from({ length: to - from + 1 }, (_, i) => from + i);
}

function getPages(page: number, pageCount: number, wide: boolean) {
  if (pageCount <= (wide ? 7 : 5)) return range(1, pageCount);
  if (wide) {
    if (page <= 4) return [...range(1, 5), "…", pageCount];
    if (page >= pageCount - 3) return [1, "…", ...range(pageCount - 4, pageCount)];
    return [1, "…", page - 1, page, page + 1, "…", pageCount];
  }
  const start = Math.max(1, page - 1);
  if (start + 2 >= pageCount - 1) return range(pageCount - 4, pageCount);
  return [...range(start, start + 2), "…", pageCount];
}

const pageClass =
  "flex size-10 items-center justify-center rounded-sm text-p1";

function List({ page, pageCount, href, wide, className }: PaginationProps & { wide: boolean; className: string }) {
  return (
    <div className={`items-center gap-3 ${className}`}>
      {page > 1 ? (
        <Link href={href(page - 1)} aria-label="Page précédente" className="text-black-mauve">
          <ArrowRight className="rotate-180" />
        </Link>
      ) : (
        <span className="w-5" />
      )}
      {getPages(page, pageCount, wide).map((item, i) =>
        typeof item === "string" ? (
          <span key={i} className={`${pageClass} bg-white-gray text-purple-gray`}>
            {item}
          </span>
        ) : (
          <Link
            key={i}
            href={href(item)}
            aria-current={item === page ? "page" : undefined}
            className={`${pageClass} ${item === page ? "bg-black-mauve text-white-gray" : "bg-white-gray text-purple-gray hover:bg-light-lilac hover:text-black-mauve"}`}
          >
            {item}
          </Link>
        ),
      )}
      {page < pageCount ? (
        <Link href={href(page + 1)} aria-label="Page suivante" className="text-black-mauve">
          <ArrowRight />
        </Link>
      ) : (
        <span className="w-5" />
      )}
    </div>
  );
}

export function Pagination(props: PaginationProps) {
  return (
    <nav aria-label="Pagination">
      <List {...props} wide={false} className="flex lg:hidden" />
      <List {...props} wide className="hidden lg:flex" />
    </nav>
  );
}
