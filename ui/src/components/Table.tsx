import { useEffect, useRef, useState } from "react";
import {
  createPaginatedRowModel,
  createSortedRowModel,
  flexRender,
  stockFeatures,
  useTable,
  type ColumnDef,
  type PaginationState,
  type RowData,
  type SortingState,
} from "@tanstack/react-table";

/** stockFeatures enables sort/page state; v9 still needs these factories or rows stay in server order. */
const appTableFeatures = {
  ...stockFeatures,
  sortedRowModel: createSortedRowModel(),
  paginatedRowModel: createPaginatedRowModel(),
};
import { Icon, Loading } from "./bits";
import { n } from "../format";
import { loadPrefs, savePrefs } from "../queries";
import { scrollToElement } from "../motion";

/** Column defs for the app's stock table features (TanStack Table v9). */
export type AppColumnDef<T extends RowData, V = any> = ColumnDef<typeof appTableFeatures, T, V>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** How many rows a page holds: 20 is the least. */
export const PAGE_SIZES = [20, 50, 100] as const;

/** The page size you last picked, kept between visits and shared by every paged list. */
export function usePageSize(): [number, (size: number) => void] {
  const [size, setSize] = useState(() => {
    const saved = Number(loadPrefs("paging", { size: 20 }).size);
    return (PAGE_SIZES as readonly number[]).includes(saved) ? saved : 20;
  });
  return [size, (s: number) => { setSize(s); savePrefs("paging", { size: s }); }];
}

/** Previous and next, where you are, and how many rows a page shows. */
export function Pager({ page, pages, total, size, onPage, onSize }: {
  page: number; pages: number; total: number; size: number; onPage: (page: number) => void; onSize: (size: number) => void;
}) {
  if (total <= PAGE_SIZES[0]) return null;
  const first = (page - 1) * size + 1;
  const last = Math.min(total, page * size);
  return (
    <nav className="pager" aria-label="Pages">
      <span className="num pager-range">{n(first)} to {n(last)} of {n(total)}</span>
      <span className="pager-steps">
        <button className="button small" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="num">Page {n(page)} of {n(pages)}</span>
        <button className="button small" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </span>
      <span className="pager-size">
        <span id="per-page">Per page</span>
        <span className="segmented" role="group" aria-labelledby="per-page">
          {PAGE_SIZES.map((s) => (
            <button key={s} aria-pressed={size === s} onClick={() => onSize(s)}>{s}</button>
          ))}
        </span>
      </span>
    </nav>
  );
}

type Props<T extends RowData> = {
  data: T[];
  columns: AppColumnDef<T>[];
  rowKey: (row: T) => string;
  selected?: string | null;
  onOpen?: (row: T) => void;
  /** B5: id of the details panel the selected row opens; set on that row as aria-controls while it is shown. */
  controls?: string;
  initialSort?: SortingState;
  rowClass?: (row: T) => string;
  sortable?: boolean;
  flexColumn?: string; // takes the width left over; every other column keeps its size
  label: string;
  paged?: boolean; // show the rows a page at a time, with a pager below
  /** row: J/K/Enter while a row is focused. page: the screen owns J/K and the shortcuts, so a click is not required first. */
  keys?: "row" | "page";
  /** Prepare headers once per render, using all filtered rows, including the rows on other pages. */
  groupRows?: (data: T[]) => (row: T) => { id: string; label: string; detail?: string; jewel?: boolean } | null;
};

/** Numbers right-aligned in tabular figures: set meta: { num: true } on the column. */
const isNum = (meta: unknown) => Boolean((meta as { num?: boolean } | undefined)?.num);
/**
 * Columns that step aside to keep a list readable:
 * meta.panelHide true hides it while a details panel is open beside the table, "narrow" only when the window is
 * 1100 px or narrower as well. meta.narrowHide hides it at 1100 px or narrower, panel or not.
 */
type Hide = { panelHide?: boolean | "narrow"; narrowHide?: boolean };
const cellClass = (id: string, meta: unknown) => {
  const hide = (meta ?? {}) as Hide;
  return [`col-${id}`, isNum(meta) && "num-col", hide.panelHide === true && "panel-hide",
    hide.panelHide === "narrow" && "panel-hide-narrow", hide.narrowHide && "narrow-hide"].filter(Boolean).join(" ");
};

/** A crisp, sortable table on the paper. A row opens its details (click, or Enter on a focused row). */
const moveRow = (row: HTMLElement, delta: number) => {
  const rows = [...row.parentElement!.querySelectorAll<HTMLElement>("tr[tabindex]")];
  const index = rows.indexOf(row);
  rows[index + delta]?.focus();
};

export function Table<T extends RowData>({
  data, columns, rowKey, selected, onOpen, initialSort = [], rowClass, sortable = true, flexColumn = "title", label, paged = false,
  keys = "row", groupRows, controls,
}: Props<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSort);
  const [size, setSize] = usePageSize();
  const [pageIndex, setPageIndex] = useState(0);
  const top = useRef<HTMLDivElement>(null);
  const pageSize = paged ? size : Math.max(1, data.length);
  const pagination: PaginationState = { pageIndex, pageSize };
  const table = useTable({
    features: appTableFeatures,
    data,
    columns,
    state: { sorting, pagination },
    onSortingChange: (s) => { setSorting(s); setPageIndex(0); },
    onPaginationChange: (updater) => {
      const next = typeof updater === "function" ? updater(pagination) : updater;
      setPageIndex(next.pageIndex);
      if (paged && next.pageSize !== size) setSize(next.pageSize);
    },
    manualPagination: !paged,
    autoResetPageIndex: false,
    manualSorting: !sortable,
    getRowId: (row) => rowKey(row),
  });
  const pages = Math.max(1, Math.ceil(data.length / size));
  const groupOf = groupRows?.(data);

  // A new set of rows (a filter or a search changed) starts again at page 1; an edit to a row doesn't move you.
  const count = data.length;
  useEffect(() => { setPageIndex(0); }, [count]);
  // A job opened from a link or a notification: turn to the page it's on.
  useEffect(() => {
    if (!paged || !selected) return;
    const at = table.getSortedRowModel().rows.findIndex((r) => r.id === selected);
    if (at >= 0) setPageIndex(Math.floor(at / size));
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  const turn = (page: number) => {
    setPageIndex(page - 1);
    scrollToElement(top.current, { block: "start", intent: "instant" }); // paging: no animation while reviewing
  };

  return (
    <>
    <div className="table-wrap" ref={top}>
      <table className="data" aria-label={label}>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((h) => {
                const can = sortable && h.column.getCanSort();
                const dir = h.column.getIsSorted();
                return (
                  <th key={h.id} className={cellClass(h.column.id, h.column.columnDef.meta)}
                    style={{ width: h.column.id === flexColumn ? undefined : `${h.column.getSize()}px` }}
                    aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : undefined}>
                    {can ? (
                      <button className="th-sort" data-dir={dir || undefined} onClick={h.column.getToggleSortingHandler()}>
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        {dir && <Icon name={dir === "asc" ? "up" : "down"} size={12} />}
                      </button>
                    ) : (
                      flexRender(h.column.columnDef.header, h.getContext())
                    )}
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.flatMap((row, index, rows) => {
            const group = groupOf?.(row.original) ?? null;
            const prev = index > 0 ? groupOf?.(rows[index - 1].original) ?? null : null;
            const header = group && group.id !== prev?.id ? (
              <tr key={`group-${group.id}`} className="job-group">
                <td colSpan={table.getVisibleLeafColumns().length}>
                  {group.jewel && <span className="jewel" aria-label="From your last run" />}
                  <span className="job-group-label">{group.label}</span>
                  {group.detail && <span className="quiet">{group.detail}</span>}
                </td>
              </tr>
            ) : null;
            const body = (
            <tr key={row.id} data-key={row.id} className={`${row.id === selected ? "is-selected" : ""} ${rowClass ? rowClass(row.original) : ""}`}
              tabIndex={onOpen ? 0 : undefined}
              aria-selected={onOpen ? row.id === selected : undefined}
              aria-controls={controls && row.id === selected ? controls : undefined}
              onClick={(e) => {
                // links open the posting; the inline controls edit in place
                if ((e.target as HTMLElement).closest("a, select, input, textarea, button, label")) return;
                onOpen?.(row.original);
              }}
              onKeyDown={(e) => {
                if (e.target !== e.currentTarget) return;
                if (keys === "page") {
                  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                    e.preventDefault();
                    moveRow(e.currentTarget, e.key === "ArrowDown" ? 1 : -1);
                  }
                  return;
                }
                if (e.key === "Enter" && onOpen) onOpen(row.original);
                if (e.key === "j" || e.key === "ArrowDown" || e.key === "k" || e.key === "ArrowUp") {
                  e.preventDefault();
                  moveRow(e.currentTarget, e.key === "j" || e.key === "ArrowDown" ? 1 : -1);
                }
              }}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} className={cellClass(cell.column.id, cell.column.columnDef.meta)}>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
            );
            return header ? [header, body] : [body];
          })}
        </tbody>
      </table>
    </div>
    {paged && (
      <Pager page={Math.min(pageIndex + 1, pages)} pages={pages} total={data.length} size={size} onPage={turn}
        onSize={(s) => { setSize(s); setPageIndex(0); }} />
    )}
    </>
  );
}

/** The table's shape while it loads. */
export function TableSkeleton({ rows = 6, label = "Loading", slow }: { rows?: number; label?: string; slow?: string }) {
  return <Loading label={label} slow={slow} rows={rows} gap={24} />;
}
