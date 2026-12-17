import { useState, type ReactNode } from "react";
import {
  columnVisibilityFeature,
  coreFeatures,
  createCoreRowModel,
  createSortedRowModel,
  flexRender,
  rowSortingFeature,
  tableFeatures,
  useTable,
  type ColumnDef,
  type ColumnSort,
  type SortingState,
} from "@tanstack/react-table";

/**
 * 共享排序表格（frontend-open-components 2026-11-05）：
 * @tanstack/react-table v9（headless）接管排序状态与行模型，DOM 仍是既有
 * `.kv-table` / `.youzi-table` 一套表格结构——视觉零变化，点击表头即排序。
 *
 * 排序指示沿用游资雷达表头的既有约定（" ▼" / " ▲"），三态：升 → 降 → 恢复数据原序；
 * 空值（null）无论升/降都排在有效值之后。
 *
 * v9 特性按需装配：只引入 rowSortingFeature 与两个行模型，控制包体。
 */

type SortValue = number | string | null;

function compareSort(a: SortValue, b: SortValue): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "zh-Hans-CN");
}

const sortableFeatures = tableFeatures({
  ...coreFeatures,
  rowSortingFeature,
  // getVisibleCells 挂在 columnVisibilityFeature 上（v9 拆分特性后按需引入）。
  columnVisibilityFeature,
  coreRowModel: createCoreRowModel(),
  sortedRowModel: createSortedRowModel(),
});

export interface DataTableColumn<T extends Record<string, any>> {
  /** 列标识（排序字段名）。 */
  key: string;
  header: string;
  /** true → th/td 追加既有 .num 类（右对齐）。 */
  numeric?: boolean;
  /** true → td 追加既有 .mono 类。 */
  mono?: boolean;
  /** 排序取值；不传则该列不可排序。 */
  sortValue?: (row: T) => SortValue;
  /** 单元格内容。 */
  cell: (row: T) => ReactNode;
  /** th 的 title（口径说明等）。 */
  headerTitle?: string;
}

interface DataTableProps<T extends Record<string, any>> {
  data: T[];
  columns: DataTableColumn<T>[];
  /** 表格 class，沿用原表（如 "kv-table factor-table"）。 */
  className: string;
  rowKey: (row: T) => string;
  /** tr 的 title（整行口径提示）。 */
  rowTitle?: (row: T) => string | undefined;
  /** 初始排序（默认无排序 = 数据原序）。 */
  initialSort?: ColumnSort;
  /** 空表提示；不传时空数据渲染空 tbody。 */
  emptyMessage?: string;
}

export function DataTable<T extends Record<string, any>>({ data, columns, className, rowKey, rowTitle, initialSort, emptyMessage }: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSort ? [initialSort] : []);

  const columnDefs: ColumnDef<typeof sortableFeatures, T, SortValue>[] = columns.map((column) => ({
    id: column.key,
    header: column.header,
    meta: { column },
    ...(column.sortValue
      ? {
          accessorFn: (row: T) => column.sortValue!(row),
          // 直接传函数，无需注册进 features.sortFns。
          sortFn: (rowA, rowB, columnId) =>
            compareSort(
              rowA.getValue<SortValue>(columnId) ?? null,
              rowB.getValue<SortValue>(columnId) ?? null,
            ),
          enableSorting: true,
        }
      : { enableSorting: false }),
    cell: (info) => column.cell(info.row.original),
  }));

  const table = useTable({
    features: sortableFeatures,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- 列定义与特性集合的泛型对齐由本组件内部保证
    columns: columnDefs as any,
    data,
    state: { sorting },
    onSortingChange: setSorting,
    // 三态循环：升 → 降 → 恢复数据原序。
    enableSortingRemoval: true,
  });

  return (
    <table className={className}>
      <thead>
        {table.getHeaderGroups().map((headerGroup) => (
          <tr key={headerGroup.id}>
            {headerGroup.headers.map((header) => {
              const column = (header.column.columnDef.meta as { column: DataTableColumn<T> } | undefined)?.column;
              if (!column) return null;
              const direction = header.column.getIsSorted();
              const sortable = header.column.getCanSort();
              return (
                <th
                  key={header.id}
                  className={`${column.numeric ? "num " : ""}${sortable ? "sortable" : ""}`.trim() || undefined}
                  aria-sort={direction === "asc" ? "ascending" : direction === "desc" ? "descending" : sortable ? "none" : undefined}
                  title={column.headerTitle}
                  {...(sortable ? { onClick: header.column.getToggleSortingHandler(), style: { cursor: "pointer" } } : {})}
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                  {direction === "asc" ? " ▲" : ""}
                  {direction === "desc" ? " ▼" : ""}
                </th>
              );
            })}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.length === 0 && emptyMessage ? (
          <tr><td colSpan={columns.length}>{emptyMessage}</td></tr>
        ) : (
          table.getRowModel().rows.map((row) => (
            <tr key={rowKey(row.original)} title={rowTitle?.(row.original)}>
              {row.getVisibleCells().map((cell) => {
                const column = (cell.column.columnDef.meta as { column: DataTableColumn<T> } | undefined)?.column;
                if (!column) return null;
                return (
                  <td key={cell.id} className={`${column.mono ? "mono " : ""}${column.numeric ? "num" : ""}`.trim() || undefined}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                );
              })}
            </tr>
          ))
        )}
      </tbody>
    </table>
  );
}
